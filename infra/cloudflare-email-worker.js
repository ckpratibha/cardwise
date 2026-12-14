/**
 * CardWise Phase 2 & 4 — Cloudflare Email Worker ($0/mo Inbound PDF Forwarder)
 *
 * Receives auto-forwarded UAE bank e-statements addressed to:
 *   u-<forwarding_token>@import.cardwise.ae
 *
 * Extracts PDF/CSV/XLSX attachments using `postal-mime`, base64-encodes them,
 * and POSTs a clean JSON payload to CardWise's `POST /api/inbound/email`
 * webhook authenticated via `X-CardWise-Webhook-Secret`.
 *
 * Setup (2 minutes):
 *   1. npm init -y && npm install postal-mime
 *   2. npx wrangler secret put CARDWISE_WEBHOOK_URL     # https://app.cardwise.ae/api/inbound/email
 *   3. npx wrangler secret put CARDWISE_WEBHOOK_SECRET  # must match INBOUND_WEBHOOK_SECRET
 *   4. npx wrangler deploy
 *   5. In Cloudflare Dashboard -> Email Routing -> Routing Rules -> Catch-all -> Send to Worker
 */

import PostalMime from "postal-mime";

const ALLOWED_EXTENSIONS = [".pdf", ".csv", ".xlsx", ".xls"];
const MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024; // 15 MB

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const chunk = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode.apply(null, chunk);
  }
  return btoa(binary);
}

function isAllowedStatementFile(filename) {
  if (!filename) return false;
  const lower = filename.toLowerCase();
  return ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export default {
  async email(message, env, ctx) {
    const recipient = (message.to || "").trim();
    const sender = (message.from || "").trim();

    // Reject obvious non-CardWise addresses early to reduce noise
    if (!/\bu-[a-f0-9]{8,64}@/i.test(recipient)) {
      message.setReject("Unknown CardWise recipient address.");
      return;
    }

    if (!env.CARDWISE_WEBHOOK_URL || !env.CARDWISE_WEBHOOK_SECRET) {
      console.error("CardWise worker missing CARDWISE_WEBHOOK_URL or CARDWISE_WEBHOOK_SECRET");
      message.setReject("Inbound service temporarily unavailable.");
      return;
    }

    try {
      const rawArrayBuffer = await new Response(message.raw).arrayBuffer();
      const parser = new PostalMime();
      const parsed = await parser.parse(rawArrayBuffer);

      const attachments = [];
      for (const att of parsed.attachments || []) {
        const filename = (att.filename || "").trim();
        if (!isAllowedStatementFile(filename)) continue;

        const contentBuf =
          att.content instanceof ArrayBuffer
            ? att.content
            : att.content?.buffer || new ArrayBuffer(0);

        if (contentBuf.byteLength === 0 || contentBuf.byteLength > MAX_ATTACHMENT_BYTES) {
          continue;
        }

        attachments.push({
          filename,
          content_type: att.mimeType || "application/pdf",
          content_base64: arrayBufferToBase64(contentBuf),
        });
      }

      if (attachments.length === 0) {
        console.log(`CardWise worker: no valid statement attachments for ${recipient}`);
        return;
      }

      const payload = {
        to: recipient,
        from: parsed.from?.address || sender,
        subject: parsed.subject || message.headers.get("subject") || "",
        date: parsed.date || message.headers.get("date") || new Date().toISOString(),
        message_id: parsed.messageId || message.headers.get("message-id") || "",
        attachments,
      };

      const resp = await fetch(env.CARDWISE_WEBHOOK_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CardWise-Webhook-Secret": env.CARDWISE_WEBHOOK_SECRET,
        },
        body: JSON.stringify(payload),
      });

      if (!resp.ok) {
        const errText = await resp.text();
        console.error(`CardWise webhook failed (${resp.status}): ${errText}`);
        // Let SMTP retry on 5xx; silently drop invalid 4xx payloads
        if (resp.status >= 500) {
          message.setReject("Temporary ingestion error, please retry.");
        }
      }
    } catch (err) {
      console.error("CardWise Cloudflare Email Worker error:", err);
      message.setReject("Failed to process inbound email.");
    }
  },
};
