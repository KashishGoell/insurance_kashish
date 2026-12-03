import { Chat } from "../../components/Chat";

export function Copilot() {
  return (
    <Chat
      persona="admin"
      title="Claims & underwriting copilot"
      suggestions={[
        "Which claims need review?",
        "Summarize flagged claims with high fraud scores",
        "Give me a portfolio overview",
        "Explain the fraud flags on the newest claim",
      ]}
    />
  );
}