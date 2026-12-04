const campaignFields = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"] as const;
type Campaign = Partial<Record<typeof campaignFields[number], string>>;

export function firstTouchCampaign(search: string): Campaign | null {
  if (search.length > 4096) return null;
  const query = new URLSearchParams(search);
  const campaign: Campaign = {};
  for (const field of campaignFields) {
    const values = query.getAll(field);
    if (!values.length) continue;
    if (values.length !== 1 || !/^[a-z0-9][a-z0-9_-]{0,47}$/.test(values[0])) return null;
    campaign[field] = values[0];
  }
  return campaign.utm_source ? campaign : null;
}

export function previewHeaders(choice: { analytics: boolean; campaign: Campaign | null }): Record<string, string> {
  const operation = choice.analytics ? globalThis.crypto?.randomUUID?.() : undefined;
  return {
    ...(operation ? { "X-Quote-Measurement": operation } : {}),
    ...(choice.campaign ? { "X-Quote-Campaign": JSON.stringify(choice.campaign) } : {}),
  };
}

export function browserEvent(event: "application_visit" | "model_upload_started",
  choice: Parameters<typeof previewHeaders>[0]) {
  const headers = previewHeaders(choice);
  if (!headers["X-Quote-Measurement"]) return;
  void fetch(`/api/commercial/analytics/${event}`, {
    method: "POST", headers, keepalive: true, referrerPolicy: "no-referrer",
  })
    .catch(() => { /* An optional observation must not interrupt quotation. */ });
}
