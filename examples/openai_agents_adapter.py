"""Use PAM with OpenAI Agents SDK without making the SDK a PAM dependency."""

from pam.adapters import OpenAIAgentsAdapter
from pam.models import Scope
from pam.service import PAMService

service = PAMService.at(".pam")
service.initialize()
adapter = OpenAIAgentsAdapter()
scope = Scope(user_id="alice", project_id="pam")

# Before invocation: append ranked PAM context to the agent instructions.
results = service.recall("Review the API change", scope=scope, limit=8)
instructions = adapter.to_instructions(
    results,
    base_instructions="You are a careful code reviewer.",
)

# agent = Agent(name="Reviewer", instructions=instructions)
# result = Runner.run_sync(agent, "Review the API change.")
result = {
    "new_items": [
        {"type": "message_output_item", "content": [{"text": "Review completed."}]}
    ],
    "final_output": "Review completed.",
}

# After invocation: normalize RunResult (or an equivalent dictionary) to Feedback.
feedback = adapter.to_feedback(
    result,
    scope=scope,
    run_id="openai-agents-run-001",
    task_key="review-api",
    outcome="success",
)
service.feedback(feedback)
print(instructions)
