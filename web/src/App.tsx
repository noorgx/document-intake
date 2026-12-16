import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileText, Loader2, LogOut, RefreshCw, Upload, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Toaster } from "@/components/ui/sonner";
import { toast } from "sonner";

// Local defaults match scripts/deploy_local.sh; on AWS set them from the Terraform outputs.
// In dev, emulator URLs go through the Vite proxy (see vite.config.ts).
const local = (u: string) => (import.meta.env.DEV ? u.replace(/^http:\/\/127\.0\.0\.1:4566/, "/aws") : u);
const API = local(import.meta.env.VITE_API_URL ?? "");
const IDP = local(import.meta.env.VITE_COGNITO_ENDPOINT ?? "http://127.0.0.1:4566");
const CLIENT_ID = import.meta.env.VITE_CLIENT_ID ?? "";

type Status = "awaiting_upload" | "processing" | "extracted" | "needs_review" | "failed";
type Row = {
  id: string;
  status: Status;
  filename: string;
  vendor: string | null;
  total: number | null;
  currency: string | null;
  problems: string[] | null;
  created_at: string;
  updated_at: string | null;
};
type LineItem = { description: string; quantity: number; unit_price: number; amount: number };
type Detail = Row & {
  fields: Record<string, unknown> & { line_items?: LineItem[] };
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
};

async function signIn(username: string, password: string): Promise<string> {
  const r = await fetch(IDP, {
    method: "POST",
    headers: { "content-type": "application/x-amz-json-1.1", "x-amz-target": "AWSCognitoIdentityProviderService.InitiateAuth" },
    body: JSON.stringify({ ClientId: CLIENT_ID, AuthFlow: "USER_PASSWORD_AUTH", AuthParameters: { USERNAME: username, PASSWORD: password } }),
  });
  const body = await r.json();
  if (!r.ok) throw new Error(body.message ?? "sign-in failed");
  return body.AuthenticationResult.IdToken as string;
}

function tenantOf(token: string): string {
  try {
    return JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")))["custom:tenant"] ?? "";
  } catch {
    return "";
  }
}

const STATUS: Record<Status, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  awaiting_upload: { label: "Awaiting upload", icon: Upload, cls: "text-muted-foreground" },
  processing: { label: "Processing", icon: Loader2, cls: "text-blue-700" },
  extracted: { label: "Extracted", icon: CheckCircle2, cls: "text-green-700" },
  needs_review: { label: "Needs review", icon: AlertTriangle, cls: "text-amber-700" },
  failed: { label: "Failed", icon: XCircle, cls: "text-red-700" },
};

function StatusBadge({ status }: { status: Status }) {
  const s = STATUS[status] ?? STATUS.processing;
  const Icon = s.icon;
  return (
    <Badge variant="outline" className={`gap-1 ${s.cls}`}>
      <Icon className={`size-3 ${status === "processing" ? "animate-spin" : ""}`} />
      {s.label}
    </Badge>
  );
}

const money = (v: unknown, cur?: string | null) =>
  typeof v === "number" ? `${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${cur ? ` ${cur}` : ""}` : "-";

function SignIn({ onToken }: { onToken: (t: string) => void }) {
  const [user, setUser] = useState("alice@northwind.test");
  const [pass, setPass] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/40 p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileText className="size-5" /> Document intake
          </CardTitle>
          <CardDescription>Sign in with your Cognito account. The tenant comes from your token.</CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="space-y-3"
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                onToken(await signIn(user, pass));
              } catch (err) {
                toast.error((err as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <Input value={user} onChange={(e) => setUser(e.target.value)} placeholder="Email" autoComplete="username" />
            <Input value={pass} onChange={(e) => setPass(e.target.value)} placeholder="Password" type="password" autoComplete="current-password" />
            <Button type="submit" className="w-full" disabled={busy}>
              {busy && <Loader2 className="size-4 animate-spin" />} Sign in
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

function DetailPanel({ doc }: { doc: Detail }) {
  const f = doc.fields ?? {};
  const rows: [string, unknown][] = [
    ["Invoice number", f.invoice_number],
    ["Vendor", f.vendor_name],
    ["Vendor tax id", f.vendor_tax_id],
    ["Buyer", f.buyer_name],
    ["Issue date", f.issue_date],
    ["Due date", f.due_date],
    ["Subtotal", money(f.subtotal, f.currency as string)],
    ["Tax", money(f.tax, f.currency as string)],
    ["Total", money(f.total, f.currency as string)],
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-2 text-base">
          <span className="truncate">{doc.filename}</span>
          <StatusBadge status={doc.status} />
        </CardTitle>
        <CardDescription className="font-mono text-xs">{doc.id}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {doc.problems && doc.problems.length > 0 && (
          <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-amber-900">
            <div className="mb-1 font-medium">Checks that failed</div>
            <ul className="list-disc space-y-0.5 pl-5">
              {doc.problems.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        <dl className="grid grid-cols-[140px_1fr] gap-x-3 gap-y-1.5">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{k}</dt>
              <dd className="font-medium">{v == null || v === "" ? "-" : String(v)}</dd>
            </div>
          ))}
        </dl>
        {f.line_items && f.line_items.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Line</TableHead>
                <TableHead className="text-right">Qty</TableHead>
                <TableHead className="text-right">Unit</TableHead>
                <TableHead className="text-right">Amount</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {f.line_items.map((l, i) => (
                <TableRow key={i}>
                  <TableCell className="max-w-48 truncate">{l.description}</TableCell>
                  <TableCell className="text-right tabular-nums">{l.quantity}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(l.unit_price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(l.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        <p className="text-xs text-muted-foreground">
          {doc.model ?? "model n/a"} · {doc.input_tokens ?? 0} tokens in, {doc.output_tokens ?? 0} out
        </p>
      </CardContent>
    </Card>
  );
}

export default function App() {
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem("idt"));
  const [docs, setDocs] = useState<Row[]>([]);
  const [selected, setSelected] = useState<Detail | null>(null);
  const [filter, setFilter] = useState<Status | "all">("all");
  const [loading, setLoading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const call = useCallback(
    async (path: string, init: RequestInit = {}) => {
      const r = await fetch(API + path, { ...init, headers: { authorization: `Bearer ${token}`, "content-type": "application/json", ...init.headers } });
      if (r.status === 401) {
        sessionStorage.removeItem("idt");
        setToken(null);
        throw new Error("session expired");
      }
      return r.json();
    },
    [token],
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setDocs((await call("/documents?limit=100")).documents ?? []);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [call]);

  useEffect(() => {
    if (token) load();
  }, [token, load]);

  if (!token)
    return (
      <>
        <SignIn
          onToken={(t) => {
            sessionStorage.setItem("idt", t);
            setToken(t);
          }}
        />
        <Toaster />
      </>
    );

  const upload = async (files: FileList | null) => {
    for (const file of Array.from(files ?? [])) {
      const r = await call("/documents", { method: "POST", body: JSON.stringify({ filename: file.name }), headers: { "idempotency-key": crypto.randomUUID() } });
      await fetch(local(r.upload_url), { method: "PUT", body: file, headers: { "content-type": "application/pdf" } });
      toast.success(`${file.name} uploaded`);
    }
    load();
  };

  const counts = docs.reduce<Record<string, number>>((m, d) => ({ ...m, [d.status]: (m[d.status] ?? 0) + 1 }), {});
  const shown = filter === "all" ? docs : docs.filter((d) => d.status === filter);

  return (
    <div className="min-h-screen bg-muted/40">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-6 py-3">
          <FileText className="size-5" />
          <span className="font-semibold">Document intake</span>
          <Badge variant="secondary">tenant: {tenantOf(token)}</Badge>
          <div className="ml-auto flex gap-2">
            <input ref={fileRef} type="file" accept="application/pdf" multiple hidden onChange={(e) => upload(e.target.files)} />
            <Button size="sm" onClick={() => fileRef.current?.click()}>
              <Upload className="size-4" /> Upload PDFs
            </Button>
            <Button size="sm" variant="outline" onClick={load} disabled={loading}>
              <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                sessionStorage.removeItem("idt");
                setToken(null);
              }}
            >
              <LogOut className="size-4" />
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto grid max-w-7xl gap-6 px-6 py-6 lg:grid-cols-[1fr_420px]">
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(["all", "extracted", "needs_review", "failed"] as const).map((k) => (
              <button
                key={k}
                onClick={() => setFilter(k)}
                className={`rounded-lg border bg-background p-3 text-left transition-colors ${filter === k ? "border-primary ring-1 ring-primary" : "hover:bg-muted"}`}
              >
                <div className="text-xs text-muted-foreground">{k === "all" ? "All documents" : STATUS[k].label}</div>
                <div className="text-2xl font-semibold tabular-nums">{k === "all" ? docs.length : (counts[k] ?? 0)}</div>
              </button>
            ))}
          </div>
          <Card className="py-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>File</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Vendor</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                  <TableHead>Uploaded</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((d) => (
                  <TableRow
                    key={d.id}
                    className={`cursor-pointer ${selected?.id === d.id ? "bg-muted" : ""}`}
                    onClick={async () => setSelected({ ...(await call(`/documents/${d.id}`)), id: d.id })}
                  >
                    <TableCell className="font-medium">{d.filename}</TableCell>
                    <TableCell>
                      <StatusBadge status={d.status} />
                    </TableCell>
                    <TableCell className="max-w-56 truncate">{d.vendor ?? "-"}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(d.total, d.currency)}</TableCell>
                    <TableCell className="text-muted-foreground">{new Date(d.created_at).toLocaleTimeString()}</TableCell>
                  </TableRow>
                ))}
                {shown.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="py-10 text-center text-muted-foreground">
                      No documents yet. Upload a PDF invoice.
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </Card>
        </div>
        <aside>
          {selected ? (
            <DetailPanel doc={selected} />
          ) : (
            <Card>
              <CardContent className="py-10 text-center text-sm text-muted-foreground">Select a document to see its fields and checks.</CardContent>
            </Card>
          )}
        </aside>
      </main>
      <Toaster />
    </div>
  );
}
