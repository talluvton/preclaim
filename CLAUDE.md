# PreClaim Project

## Overview

PreClaim is an AI-powered application that interviews users
in Hebrew and generates structured draft statements of claim
for Israeli small claims courts.

The project requirements are defined in:

@requirements.md

Strictly follow the defined scope. Do not introduce
unnecessary features or additional legal requirements.

## Development Process

When instructed to build a feature:

1. Review the project requirements and relevant existing code.
2. Follow the complete feature-dev workflow.
3. Thoroughly test the feature with unit and integration tests.
4. Fix any identified issues before completing the feature.

Use Context7 when working with library and framework
documentation.

## AI Design

- Use the Anthropic Python SDK for LLM integration.
- Use structured outputs with Pydantic models.
- Maintain structured conversation state.
- Identify missing information and ask focused follow-up questions.
- Never fabricate facts, personal details, evidence, or legal references.
- Keep prompts separate from application logic.
- Validate generated documents before presenting them to the user.

## Technical Design

- The backend must be written in Python.
- The backend must be located in backend/.
- Use FastAPI, Pydantic, and uv for the backend.
- The frontend must be located in frontend/.
- Use Next.js, TypeScript, and Tailwind CSS for the frontend.
- Keep all LLM calls and agent logic in the backend.
- Use environment variables for API keys and secrets.
- No authentication, database, Jira integration, or RAG.
- Support local development on Windows.

## Code Quality

- Keep the code simple, modular, readable, and maintainable.
- Avoid unnecessary dependencies and overengineering.
- Use type hints in Python.
- Use logging instead of print statements in the backend.
- Handle errors explicitly.
- Use English for code, comments, and technical documentation.

## User Interface

- The interface must be in Hebrew.
- Support right-to-left (RTL) layout.
- The interface should be clean, professional, and intuitive.
- Support conversational information collection.
- Allow users to review and edit the generated draft.
- Allow users to export the final document.

## Document Generation and Export

- Generate the statement of claim in Hebrew.
- Use a fixed document template containing the six sections
  defined in requirements.md.
- Support proper RTL layout and Hebrew typography.
- Allow users to review and edit the generated document
  directly within the application.
- Support downloading the edited document in Markdown (.md)
  and PDF (.pdf) formats.
- Ensure the exported document reflects the user's latest edits.

## Testing

- Use pytest for backend testing.
- Test the scenarios defined in requirements.md.
- Test missing information, conflicting information,
  and incomplete user responses.
- Test LLM output validation and API error handling.
- Use synthetic personal information for testing.