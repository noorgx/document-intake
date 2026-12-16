variable "region" {
  type    = string
  default = "us-east-1"
}
variable "env" {
  type    = string
  default = "prod"
}
variable "dist_dir" {
  description = "Folder with <lambda>.zip built by cargo lambda (arm64)"
  type        = string
  default     = "../../dist"
}
variable "model_id" {
  description = "Bedrock inference profile for field extraction"
  type        = string
  default     = "us.anthropic.claude-haiku-5-5"
}
variable "github_repository" {
  type = string
}
variable "alarm_email" {
  type = string
}
variable "web_origins" {
  description = "Origins allowed to call the API from a browser (the review UI)"
  type        = list(string)
  default     = []
}
