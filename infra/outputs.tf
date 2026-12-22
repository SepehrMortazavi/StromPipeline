output "github_role_arn" {
  description = "Value for the repository variable AWS_ROLE_ARN."
  value       = aws_iam_role.github.arn
}

output "image_repository" {
  description = "Value for the repository variable ECR_REPOSITORY."
  value       = aws_ecr_repository.pipeline.repository_url
}

output "landing_bucket" {
  description = "Bucket with the unchanged API responses."
  value       = aws_s3_bucket.landing.id
}

output "run_now" {
  description = "Command that starts a run outside the schedule."
  value = join(" ", [
    "aws ecs run-task --region ${var.region}",
    "--cluster ${aws_ecs_cluster.main.name}",
    "--task-definition ${aws_ecs_task_definition.pipeline.family}",
    "--launch-type FARGATE",
    "--network-configuration",
    "'awsvpcConfiguration={subnets=[${aws_subnet.public[0].id}],securityGroups=[${aws_security_group.task.id}],assignPublicIp=ENABLED}'",
  ])
}
