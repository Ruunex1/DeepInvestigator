"""Run one explicitly confirmed, bounded Amazon Bedrock Converse request."""

from __future__ import annotations

import argparse

from deepinvestigator.llm.models import ChatMessage, CompletionRequest, MessageRole
from deepinvestigator.llm.providers import BedrockProvider, ProviderError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="eu-north-1")
    parser.add_argument("--model-id", default="openai.gpt-oss-120b-1:0")
    parser.add_argument(
        "--confirm-live-aws",
        action="store_true",
        help="Required acknowledgement before the paid inference request is made.",
    )
    arguments = parser.parse_args()
    if not arguments.confirm_live_aws:
        parser.error("Refusing live Bedrock inference: pass --confirm-live-aws to continue.")

    provider = BedrockProvider(region_name=arguments.region)
    try:
        response = provider.complete(
            CompletionRequest(
                model=arguments.model_id,
                messages=[
                    ChatMessage(
                        role=MessageRole.USER,
                        content="In one sentence, what is Amazon Bedrock?",
                    )
                ],
            )
        )
    except ProviderError as error:
        parser.error(str(error))

    print(response.content)
    print(
        f"\n[{response.input_tokens or 0} in, {response.output_tokens or 0} out; "
        f"{response.inference_latency_ms or 0} ms inference, "
        f"{response.request_latency_ms or 0} ms request]"
    )


if __name__ == "__main__":
    main()
