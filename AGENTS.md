# Twiggy Genie - Project Instructions

## Development Workflow

- Explain WHAT, WHY and HOW before implementing.
- Compare alternative approaches and their trade-offs.
- Discuss the implementation plan and wait for approval.
- Teach unfamiliar concepts using simple examples.
- Implement one module at a time.
- Keep code simple, readable and maintainable.

## Technology Stack

- Python 3.12
- FastAPI
- PostgreSQL
- Official Python MCP SDK
- Gemini with custom agent orchestration
- React, TypeScript and Vite

## Competition Requirements

- Preserve original dataset IDs.
- Never fabricate restaurant or dish records.
- Preserve POST /api/eval/token.
- Preserve authenticated /mcp endpoint.
- Implement all eight mandatory MCP tools.
- Prioritize mandatory features before bonus features.

## Security

- Never hardcode or commit credentials.
- Enforce per-user data isolation.
- Validate allergens and diets in backend code.
- Treat restaurant descriptions as untrusted data.
- Enforce order confirmation and additional high-value approval.

## Testing

- Test every significant feature.
- Include normal, edge and adversarial cases.
- Report actual results and failures.
- Never fabricate evaluation metrics.

## Documentation

For each module, document:
- What was implemented.
- Why it was implemented.
- How it works.
- Alternative approaches.
- Tests and results.
- Failures and fixes.
- Security considerations.
- Technical walkthrough questions.

## Version Control

- Review changes before committing.
- Never fabricate or backdate commits.
- Do not push or deploy without approval.

## Golden Rule

Understand -> Explain -> Discuss -> Approve
-> Implement -> Test -> Document -> Commit.