/**
 * CardWise — $0 Domain-Free Inbound Statement Bridge (Google Apps Script)
 *
 * Turns any free Gmail account (e.g. cardwiseuae@gmail.com) into a private
 * multi-tenant statement forwarding receiver using Gmail "+" addressing:
 *   cardwiseuae+u-<user-token>@gmail.com
 *
 * Setup (2 minutes, 100% free forever — zero custom domain, zero Postmark):
 *   1. Open https://script.google.com while signed into cardwiseuae@gmail.com
 *   2. Click "New project" -> rename to "CardWise Inbound Bridge"
 *   3. Replace everything in Code.gs with this script and fill in WEBHOOK_SECRET
 *   4. Save (Ctrl+S), run `processCardWiseInbox` once to grant Gmail permission
 *   5. Click the Clock icon (Triggers) on the left -> "+ Add Trigger":
 *        - Function: processCardWiseInbox
 *        - Event source: Time-driven
 *        - Type: Minutes timer -> Every minute
 *        - Save!
 *
 * Privacy: Every processed message is immediately marked read and moved to Trash
 * after CardWise confirms receipt (HTTP 200), keeping the relay inbox clean.
 */

var CARDWISE_WEBHOOK_URL = "https://cardwise-production-b72411c3.up.railway.app/api/inbound/email";
var CARDWISE_WEBHOOK_SECRET = "PASTE_YOUR_INBOUND_WEBHOOK_SECRET_HERE";

function processCardWiseInbox() {
  var threads = GmailApp.search("in:inbox is:unread", 0, 10);
  if (!threads || threads.length === 0) {
    return;
  }

  for (var t = 0; t < threads.length; t++) {
    var messages = threads[t].getMessages();
    for (var m = 0; m < messages.length; m++) {
      var msg = messages[m];
      if (!msg.isUnread()) {
        continue;
      }

      var deliveredTo = "";
      var forwardedTo = "";
      try {
        deliveredTo = msg.getHeader("Delivered-To") || "";
        forwardedTo = msg.getHeader("X-Forwarded-To") || "";
      } catch (e) {
        deliveredTo = "";
      }

      var toHeader = msg.getTo() || "";
      var recipientCandidates = deliveredTo + " " + forwardedTo + " " + toHeader;

      // Fallback: inspect raw email headers in case multiple Delivered-To headers exist
      if (recipientCandidates.toLowerCase().indexOf("+u-") === -1) {
        try {
          var rawHead = (msg.getRawContent() || "").slice(0, 4000);
          var match = rawHead.match(/[A-Za-z0-9._%+-]+\+u-[a-f0-9]{8,64}@[A-Za-z0-9.-]+/i);
          if (match && match[0]) {
            deliveredTo = match[0];
            recipientCandidates += " " + match[0];
          }
        } catch (e) {}
      }

      // Only relay emails addressed to a CardWise "+u-<token>@" recipient
      if (recipientCandidates.toLowerCase().indexOf("+u-") === -1) {
        continue;
      }

      var rawAttachments = msg.getAttachments({ includeInlineImages: false, includeAttachments: true });
      var attachmentsPayload = [];

      for (var a = 0; a < rawAttachments.length; a++) {
        var att = rawAttachments[a];
        var fname = att.getName() || "statement.pdf";
        var lower = fname.toLowerCase();
        var allowed =
          lower.endsWith(".pdf") ||
          lower.endsWith(".csv") ||
          lower.endsWith(".xlsx") ||
          lower.endsWith(".xls");

        if (!allowed) {
          continue;
        }

        // Skip attachments larger than 14 MB (matches CardWise backend limit safely)
        var bytes = att.getBytes();
        if (!bytes || bytes.length === 0 || bytes.length > 14 * 1024 * 1024) {
          continue;
        }

        attachmentsPayload.push({
          Name: fname,
          ContentType: att.getContentType() || "application/octet-stream",
          Content: Utilities.base64Encode(bytes),
        });
      }

      var payload = {
        OriginalRecipient: recipientCandidates,
        DeliveredTo: deliveredTo,
        To: toHeader,
        From: msg.getFrom() || "",
        Subject: msg.getSubject() || "",
        Date: msg.getDate() ? msg.getDate().toUTCString() : "",
        MessageID: msg.getId(),
        TextBody: (msg.getPlainBody() || "").slice(0, 8000),
        Attachments: attachmentsPayload,
      };

      var response = UrlFetchApp.fetch(CARDWISE_WEBHOOK_URL, {
        method: "post",
        contentType: "application/json",
        headers: {
          "X-CardWise-Webhook-Secret": CARDWISE_WEBHOOK_SECRET,
        },
        payload: JSON.stringify(payload),
        muteHttpExceptions: true,
      });

      var code = response.getResponseCode();
      Logger.log("CardWise webhook HTTP " + code + " for msg " + msg.getId() + ": " + response.getContentText().slice(0, 300));

      // Mark read & move to Trash on success (200) or unknown recipient (404) so it doesn't loop forever
      if (code === 200 || code === 404) {
        msg.markRead();
        msg.moveToTrash();
      }
    }
  }
}
