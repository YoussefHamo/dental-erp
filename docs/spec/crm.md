# CRM - module brief

Scope settled with Youssef 6 Dec 01:47. Manual logging only: no WhatsApp, Facebook or page integration. Every contact becomes a patient record; there is no lead or prospect entity.

## Shape

One per branch. Each branch has its own call centre, its own moderation, its own contact log, its own complaint queue. Nothing crosses between branches.

The patient file is NOT branch-scoped and must not change here. A patient registered in Miami is the same patient record everywhere, as it is today. Only the CRM records are per branch.

## Roles

- Call centre: logs calls only.
- Moderation: logs WhatsApp, page messages and social media only.
- Manager and owner: may log any channel.
- Any of them may book and may take a complaint.

Enforce by capability, branch-scoped like everything else: crm.callcentre, crm.moderation, crm.complaint_manage. Manager and owner hold all three.

## Contact log

Fields: patient (required), channel (call / whatsapp / page / social), direction (in / out), outcome (booking / complaint / inquiry / follow-up), note, created_by, branch, created_at. Optional link to the appointment it produced and to the complaint it raised.

The patient is required. If the caller is new, the patient is created inline from the same screen with name and phone only; the rest of the file is completed later. If a patient with that phone exists, the screen finds them and links - never create a duplicate.

A booking made from a contact opens the normal booking flow. The appointment records its source (call centre / moderation) and the staff member who booked it.

## Complaint

Fields: patient, channel, subject, opened_by, status (open / handled / closed), handled_by, resolution note, timestamps for each transition.

The queue shows open complaints, oldest first, to everyone in the branch. No assignment.

## Screen

One small screen: today's contacts per staff member by channel, bookings that came through the CRM, open complaints. No further reporting in this wave.

## Not in this

No distribution or assignment. No SLA timers. No cross-branch view except for the owner. No analytics beyond the counts above.
