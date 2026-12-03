import { Chat } from "../../components/Chat";

export function Assistant() {
  return (
    <Chat
      persona="client"
      title="Insurance assistant"
      suggestions={[
        "What products do you offer?",
        "Show my policies",
        "How much would auto cover for a 30 year old cost?",
        "What's the status of my claims?",
        "Do I have any unpaid invoices?",
      ]}
    />
  );
}