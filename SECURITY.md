# Reporting a security issue

Keep vulnerability details out of public issues, pull requests and attachments.
Even a redacted report can reveal customer records or credentials.

## Report privately

1. Open the repository's [Security tab](https://github.com/farhan-t-dev/shadow-eval/security).
   If **Report a vulnerability** is available, use that private form.
2. If the button is missing, open a blank issue asking only for a private
   security contact. Wait for a private channel before sharing any details.
3. Include the affected version or commit, the command with placeholders,
   the smallest synthetic reproduction, the expected and actual results,
   and who could be affected. Omit tokens, raw logs and customer data even
   in a private report.

Maintainers can [enable private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository).
Adding this file alone does not enable it.

## Scope

Report unexpected file access during adapter parsing or path handling,
missed redactions, HTML output that treats input as executable content,
or unexpected disclosure of fields to a judge. If possible, indicate
whether the problem also occurs with the offline default judge.

This project is in alpha. Use the current `main` branch as the reference
for reports. Include the original version even if you cannot retest on
`main`. There is no guaranteed backport or response schedule.

## Before sharing results

Redaction is best effort. Inspect all report formats before sharing.
Choosing `--judge llm` sends compared values to the configured endpoint.
A provider may retain them under its own policy. Report redaction does
not prevent that transfer. Use synthetic data for the demo. Its results
do not establish production readiness.
