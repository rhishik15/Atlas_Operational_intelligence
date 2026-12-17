# Northstar Systems \- Atlas Operations Sample Data

This fictional sample package is for **Project 3: Atlas Operations Intelligence Assistant**.

## Files

- `operations_issues.csv`: 84 issue records from August-October 2026\.  
- `operations_sop.pdf`: internal category ownership, priority response guidance and escalation SOP (for RAG).  
- `operations_sop.docx`: editable version of the same reference document.

## Dataset fields

| Column | Meaning |
| :---- | :---- |
| issue\_id | Unique issue identifier |
| reported\_at | Report date and time (YYYY-MM-DD HH:MM) |
| region | North / South / East / West |
| team | Responsible operations team |
| issue\_category | Category of reported issue |
| priority | Low / Medium / High / Critical |
| status | Open / In Progress / Resolved / Closed |
| resolution\_time\_hours | Hours to resolve or close; blank while unresolved |
| issue\_description | Free-text issue description |

## Important analysis rules

- **One row \= one issue.** Count unique `issue_id` for total issues.  
- Unresolved \= `Open` \+ `In Progress`. Completed \= `Resolved` \+ `Closed`.  
- Average resolution time uses completed records with a valid numeric duration. Do not replace blank unresolved durations with zero.  
- Group `reported_at` by calendar month for monthly totals.  
- Team and issue category are already supplied. **You do not need to train a classifier.**  
- The SOP is for policy questions; the CSV is the numeric source of truth.

## Example questions

1. How many issues occurred during the three-month period?  
2. Which category was most frequent?  
3. Which team received the most issues?  
4. How many issues are still Open or In Progress?  
5. What is the average resolution time among completed issues?  
6. How did issue counts change by month?  
7. Who owns a Data Quality issue according to the SOP?  
8. What must happen for Critical-priority issues?  
9. Does the SOP provide a 24/7 customer support phone number?

&nbsp;