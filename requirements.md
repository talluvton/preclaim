# PreClaim — Project Requirements

## Project Objective

PreClaim is an AI agent that interviews individuals without legal expertise and generates a draft statement of claim for an Israeli small claims court.

The goal is not to build a comprehensive legal assistant, but to demonstrate effective agent design: identifying missing information, managing conversations, prompt engineering, output quality assurance, and handling edge cases.

## Functional Requirements

1. **Information collection** — Conduct a conversation in Hebrew to collect the information needed to draft the claim, including claimant and defendant details, case facts, the claim amount, previous attempts to resolve the dispute, and available evidence and documents.

2. **Draft generation** — Generate a structured statement of claim in Hebrew, following the six sections of the conventional Israeli small claims format defined for this project:
   - Title
   - Party details
   - Factual background
   - Grounds for the claim
   - Requested relief
   - List of attachments

3. **Final output** — Provide an editable draft in plain text, PDF, or Markdown format.

## Test Scenarios

Evaluate the agent using the following scenario and at least one additional scenario, such as a rental dispute, a dispute with a service provider, or a defective product claim.

### Example: Defective Air Conditioner

<div dir="rtl" lang="he">

קניתי מזגן בסכום 3,200 ₪ בחנות X, המזגן התקלקל אחרי שבועיים, פניתי לחנות 3 פעמים והם מסרבים להחזיר כסף או לתקן. אני רוצה לתבוע אותם.

</div>

### Evaluation Criteria

- Does the agent identify missing information, such as the purchase date, full store details, address, and whether a receipt is available?
- Does the agent ask focused questions without overwhelming the user with unnecessary questions?
- Is the generated document written in clear, correct, and professional Hebrew?
