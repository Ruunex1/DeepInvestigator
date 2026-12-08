# M6.4b: manual private ECR publication

## Reported verified result

The following details were supplied by the developer from the completed manual
workflow. They were not independently queried during this documentation task.

| Item | Observed value |
| --- | --- |
| Region | `eu-north-1` |
| Repository | `deepinvestigator` (private) |
| Repository settings | Immutable image tags; AES-256 encryption |
| Local image | `deepinvestigator:m6-4a`, ID `4f1e7df47f69` |
| Local image size | 210,750,205 bytes |
| Published tag | `ff74327` |
| Remote image digest | `sha256:e1a7b0bcd5df2d48b46020bce6d3967595692c53949bd36afeb072d31b7d53e3` |
| Remote image size | 83,741,118 bytes |
| Status | `ACTIVE` |
| Push timestamp | `2026-12-03T15:16:20.324000+01:00` |

All seven layers were reported pushed; `aws ecr describe-images` independently
confirmed the remote image and digest. Docker's local image size and ECR's
compressed image size are different representations: local image size reflects
the unpacked image layers, while ECR reports compressed layer data. They are
not expected to match and do not establish source provenance.

## Authentication troubleshooting

1. The AWS CLI session authenticated through `aws login` worked.
2. Docker login failed when saving ECR credentials with the Docker Desktop
   credential helper; switching to the Windows credential helper produced the
   same underlying error: `The stub received bad data.`
3. Amazon ECR Credential Helper 0.6.0 was already installed with Docker Desktop.
   Docker was configured with a registry-specific `credHelpers` entry using
   `ecr-login`.
4. The helper initially did not discover credentials from the existing AWS
   login session and fell back to EC2 instance metadata (IMDS).
5. Temporary credentials were exported into the current Windows CMD session,
   and `AWS_EC2_METADATA_DISABLED=true` temporarily disabled IMDS discovery.
6. The credential helper returned exit code 0; Docker push then succeeded.
   Temporary credential environment variables were cleared, and the original
   AWS CLI session still worked according to `aws sts get-caller-identity`.

This behavior suggests a credential-provider compatibility issue. The exact
underlying SDK incompatibility has not been conclusively established.

## Reproduce the Windows CMD workflow

These commands are a documented manual workflow, not an instruction to push
again. Publication creates or changes remote image state and requires approval.
Use a private, already existing repository and a new approved tag when tag
immutability is enabled. Replace `<ACCOUNT_ID>`, `<REGION>`, and `<TAG>` with
your own values; do not save credentials in files, shell history, or tickets.

Configure the registry-specific entry in Docker's existing configuration,
preserving all other entries. Replace the placeholder registry host below:

```json
{
  "credHelpers": {
    "<ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com": "ecr-login"
  }
}
```

In a dedicated CMD window with a working `aws login` session and the helper
installed, run the following. The single `%i` form is for interactive CMD; a
batch file needs `%%i`. The loop sets variables without printing their values.

```cmd
for /f "delims=" %i in ('aws configure export-credentials --profile default --format windows-cmd') do @%i
set AWS_EC2_METADATA_DISABLED=true
docker tag deepinvestigator:m6-4a <ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/deepinvestigator:<TAG>
docker push <ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/deepinvestigator:<TAG>
aws ecr describe-images --region <REGION> --repository-name deepinvestigator --image-ids imageTag=<TAG> --query "imageDetails[0].{digest:imageDigest,size:imageSizeInBytes,status:imageStatus}" --output json
```

Compare the returned digest with the intended published digest; do not include
credential values or account identifiers in shared output. In the same CMD
window, clear the temporary environment variables immediately afterward:

```cmd
set AWS_ACCESS_KEY_ID=
set AWS_SECRET_ACCESS_KEY=
set AWS_SESSION_TOKEN=
set AWS_CREDENTIAL_EXPIRATION=
set AWS_EC2_METADATA_DISABLED=
```

These commands clear variables in that CMD process; they do not revoke the
temporary credentials, delete the AWS CLI login session, or clear variables in
other processes. Close the dedicated CMD window afterward. If the variables
already had values, use a fresh CMD window so clearing them does not destroy a
pre-existing environment. Avoid printing the output of identity checks into
shared logs because it can include account and role identifiers.

## Provenance and next steps

The tag `ff74327` was assigned after the local image was built. The image was
built before the packaging commit, while unrelated working-tree changes
existed. The tag and digest identify the published artifact; neither proves it
was reproducibly built from that commit. Follow-up work should verify provenance
and perform a clean build from a known commit, pin base-image digests, and
record build inputs and resulting digest. At the time of this ECR report,
M6.3b was blocked pending AWS Support and M6.5 had not started; see the
[M6.5 report](m6-5-ecs-fargate.md) for subsequent user-reported smoke tests.
