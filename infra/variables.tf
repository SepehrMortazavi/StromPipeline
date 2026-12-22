variable "region" {
  description = "AWS region for all resources."
  type        = string
  default     = "eu-central-1"
}

variable "alert_email" {
  description = "Address that receives a message when a run fails or the budget is exceeded."
  type        = string
}

variable "schedule" {
  description = "Time of the daily run as an EventBridge cron expression, in German local time."
  type        = string
  default     = "cron(30 6 * * ? *)"
}

variable "github_repository" {
  description = "Repository whose main branch may push container images."
  type        = string
  default     = "SepehrMortazavi/StromPipeline"
}

variable "monthly_budget_usd" {
  description = "Monthly cost at which a warning is sent."
  type        = number
  default     = 25
}

variable "deletion_protection" {
  description = "Protect the database against deletion. Set to false before destroying the stack."
  type        = bool
  default     = true
}
