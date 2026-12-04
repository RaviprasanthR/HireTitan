# Tracking your connection requests

Climb keeps a record of the LinkedIn connection requests you send for a job, notices when one is
accepted, and reminds you to follow up. **Climb never sends a request or a message.** You send them
on LinkedIn yourself; Climb only records them and writes the message text for you to copy.

## 1. Record a request

- Open a job and choose **Record a connection request**. Pick the person from the company's
  contacts, or add them (name, role and LinkedIn profile link). Today is the date unless you change
  it, for example when you sent it on Monday.
- You can also tell Mikasa: "I sent a connection request to Priya, the engineering manager at Acme,
  for the backend job."
- The request is **Pending**. If the job was not in your pipeline yet, it becomes *inquired via
  connection request*. A job you already applied to stays applied.
- A person you add is saved as a contact of the company. If the company is not on your list, Climb
  asks before adding it.
- Recorded by mistake? **Undo** removes the request and anything that was added only for it.

## 2. Accepted requests

- When LinkedIn emails you that someone accepted, the next **mail check** finds the matching Pending
  request by the person's profile link, or by name when there is no link, and marks it **Accepted**
  on the email's date. No AI is used to read these emails.
- Home then shows "Priya accepted your connection request: send your message?". It opens Mikasa
  with a LinkedIn message draft for that person and job, written only from your confirmed profile
  and the job. Copy it, send it on LinkedIn, and mark it sent: the request becomes **Messaged**.
- When two requests could match (two people with the same name, or one person for two jobs), Climb
  changes nothing and asks you which one it was.
- An acceptance that matches nothing you recorded is offered once, so you can record it for a job
  or dismiss it for good. Reading the same email again changes nothing. A wrong match can be undone.

## 3. Requests that wait

- After more than 7 days Pending, Home asks: **Keep waiting** (asked again after another 7 days),
  **Accepted** (you saw it on LinkedIn), or **Gave up** (closes it; it stays in the history).
- An Accepted request with no message recorded after 7 days gets one more "send your message?".

## 4. The Connections tab

**In pipeline → Connections** lists every request: person, role, company, job, date sent, status
and days waiting. Filter by status, and use the next action on a row (accept, write the message,
give up). Every change can be undone for 7 days.

## 5. LinkedIn mail in a second Gmail account

If LinkedIn writes to a different Gmail than your job alerts, open **Settings → Gmail** and, under
*Gmail accounts*, choose **Use a different account** for the LinkedIn account. Follow the two steps
on the page; the details are in [Connect Gmail](../gmail-setup.md#a-second-gmail-account-for-linkedin).

- All LinkedIn mail (alerts, confirmations and acceptances) is read only from that account, and
  everything else only from the job-search account. Only mail that arrives after you connect it is
  read.
- Each account is connected, disconnected and checked on its own. If one fails, the other is still
  read, and the check summary says which account needs reconnecting.
- **Disconnect** on the LinkedIn account returns it to *Same as job-search account*.
- Connecting the same address in both places is treated as one connection.

### Two ways to avoid a second account

1. **Make the job-search Gmail your LinkedIn primary email.** In LinkedIn, go to Settings, then
   Sign in & security, then Email addresses. Add the job-search address and make it primary.
   LinkedIn then writes to it and Climb reads it as before.
2. **Forward LinkedIn mail with a Gmail filter.** In the account LinkedIn writes to, create a filter
   for mail from `linkedin.com` and forward it to the job-search address. Caveat: a forwarded email
   may not keep LinkedIn as its sender (it can show your own address, or a forwarding address), and
   then Climb does not recognise it as LinkedIn mail. If acceptances are not noticed, use the second
   account instead.
