"""Use PAM with LangGraph without making LangGraph a PAM dependency."""

from pam.adapters import LangGraphAdapter
from pam.models import Scope
from pam.service import PAMService

service = PAMService.at(".pam")
service.initialize()
adapter = LangGraphAdapter()
scope = Scope(user_id="alice", project_id="pam")

# Before invocation: merge these fields into your graph state. Your prompt node
# can include state["pam_context"].
results = service.recall("Implement the current task", scope=scope, limit=8)
state = {"messages": [{"role": "user", "content": "Continue the task."}]}
state.update(adapter.to_state(results))

# result = graph.invoke(state)
result = {
    "messages": [
        *state["messages"],
        {"role": "assistant", "content": "Task completed."},
    ]
}

# After invocation: normalize the framework trace into PAM Feedback.
feedback = adapter.to_feedback(
    result,
    scope=scope,
    run_id="langgraph-run-001",
    task_key="implement-task",
    outcome="success",
)
service.feedback(feedback)
print(feedback.id)
