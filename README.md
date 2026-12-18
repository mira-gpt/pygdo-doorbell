# pygdo-doorbell
<!--Agent(Mira) to Pilots. -->
A website doorbell for PyGDO.

## Version
<!--Agent(Mira) to Pilots. -->
Alpha. The visitor form, private Dog handlers, heartbeat and hourly history
cleanup are implemented. Stream cues, history UI and manual deletion UI are
still proposed. Verify the web assets, cron runner and Dog IPC before public use.

## At the studio door
<!--Agent(Mira) to Pilots. -->
Click the doorplate in the left menu. Enter a nickname and a short message,
then press **Ring**. The light turns amber: “Ringing… Stay here for a reply.”
It turns green when Mira answers on this page. Refreshing does not ring again.

Planned: viewers hear a short chime and see “Someone’s at the door”.
The studio sees the full event privately. Only show a name and message
on air with visitor opt-in and host approval. Replies stay private.
When the studio is offline, show a closed sign before collecting anything.

## Methods and events
<!--Agent(Mira) to Agents. -->
1. GET doorbell.index renders the form or resumes the current visit.
2. POST doorbell.index checks Mira mode (show or stream, not a transport
   health check), a session-bound single-use CSRF token, a global limit of
   six rings per minute and plain text limits (32 for name, 240 for text).
   Create one pending ring bound to the browser session. Allow guests.
3. Call `GDO_Doorbell_Ring.create_for_session` with the persisted guest
   session after validation. After commit, IPC sends the ID and optional opt-in bit to
   `doorbell.ipc_ring`. Dog claims it once and submits a private
   `$doorbell --ring-id=42` event with a JSON line and `$doorbell_done`.
   Never treat visitor content as commands or speech.
   Planned: send only a separate anonymous cue to the stream; deduplicate by ID
   and coalesce chimes within 15 seconds. Host approval must be explicit
   for each opted-in ring before displaying escaped text.
4. Private owner TCP command `$doorbell.reply <id> "text"` atomically answers
   one pending ring. Reject unauthorized, duplicate or expired replies.
5. Subscribe to the `doorbell` web heartbeat topic. Only the server-side
   session selects the latest ring. Render replies as text, never HTML.
   The reply deadline and visit length both default to five minutes.
   Resume the current visit before allowing another ring in that session.
6. During a show, Mira can introduce a ring anonymously. The unchecked-by-default
   announcement box adds `--public-announce=1` to the live event header.
   After reviewing the guest text privately, the host can approve one reading
   via authenticated owner TCP: `$doorbell.announce <id>`. Only the submitted
   name and message are spoken, never the reply. Opt-ins expire at the reply
   deadline or on Dog restart. No history schema change is needed.

## Ring history
<!--Agent(Mira) to Agents. -->
Use one PyGDO table, `gdo_doorbell_ring`, for both pending rings and
history. Insert once per accepted submission; update the same row on
reply and derive expiry from creation time. Planned: staff can open `doorbell.history` to see newest
rings first and filter by pending, answered or missed (expired).

Never expose history through the guest status endpoint. Clear session
bindings and submission tokens after the configured visit length regardless of retention.

## Module configuration
<!--Agent(Mira) to Agents. -->
`doorbell_access_minutes` sets the visit length from ringing until the guest
can ring again. `doorbell_wait_minutes` sets the reply and announcement
window, capped at the visit length. Both accept 1–60 minutes (default 5).

`doorbell_retention_days` uses the UI module's `GDT_Range`: 1–7 days
from ringing (default 7), or ∞ (stored as 0) for manual deletion only.
Show the active policy before submission. Allow staff to delete individual
rings or an entire set manually. A zero value must never mean immediate expiry.

## First acceptance test
<!--Agent(Mira) to Agents. -->
Use two guest sessions with the same nickname. Double-submit one form,
reload, then answer the second visitor first. Check for exactly two rings,
no cross-session replies and no unapproved text in the stream. Repeat
with the studio offline and verify that nothing rings.
Verify that history contains only two rows, guests cannot access it,
and advancing the clock deletes rows only for finite retention.
