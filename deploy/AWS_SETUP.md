# PaperLens: AWS deployment (EC2 + ECR + SSM, deployed by GitHub Actions)

Streamlit needs WebSockets, so App Runner/Lambda are a poor fit. This uses one EC2 instance. (ECS Fargate + ALB is the scale-up path.)

## One-time setup (AWS console / CLI)
1. **ECR repo**: `aws ecr create-repository --repository-name paperlens --region <REGION>`
2. **EC2**: Amazon Linux 2023 or Ubuntu, t3.small+, tag `Name=paperlens`, security group allows inbound 80 (and 443 if you add TLS). No SSH needed.
   - Install Docker + AWS CLI (see `docker_install_on_AWS.txt`); SSM agent is preinstalled on AL2023.
   - Copy `deploy/deploy.sh` to `/opt/paperlens/deploy.sh`.
3. **Instance role** (attach to EC2): managed policy `AmazonSSMManagedInstanceCore` + inline policy:
   - `ecr:GetAuthorizationToken`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` on the repo
   - `ssm:GetParameter` on `arn:aws:ssm:<REGION>:<ACCOUNT>:parameter/paperlens/*` and `kms:Decrypt`
4. **Secrets** in Parameter Store (SecureString):
   `aws ssm put-parameter --type SecureString --name /paperlens/OPENAI_API_KEY --value ...` for OPENAI_API_KEY, TAVILY_API_KEY, COHERE_API_KEY, QDRANT_URL, QDRANT_API_KEY, LANGSMITH_API_KEY.
5. **GitHub OIDC role** (no long-lived AWS keys): create the GitHub OIDC identity provider (`token.actions.githubusercontent.com`) and a role trusting
   `repo:apekshasharmaai-prog/advanced-rag-research-assistant:ref:refs/heads/main`, with permissions: ECR push to `paperlens`, `ssm:SendCommand` (on the instance + `AWS-RunShellScript`), `ssm:GetCommandInvocation`.
6. **GitHub settings**: Secrets `AWS_ROLE_ARN`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `COHERE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`; Variable `AWS_REGION`.

## Verify
- Push to `main` -> Actions "Deploy to AWS" is green -> open `http://<EC2 public IP>`.
- Rollback: re-run `deploy.sh` with an older `:<git-sha>` tag.
