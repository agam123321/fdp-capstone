# Meeting Notes: Inventory Item Migration Workshop

| Attribute | Value |
|---|---|
| Date | TBD |
| Attendees | Supply Chain business owner (name TBD), Data migration lead (name TBD), Fusion functional consultant (name TBD) |
| Purpose | Walk through the BRD for the Inventory Item migration and capture decisions |

## Discussion

1. Scope and volume. The team confirmed the item master migration covers 45,000+ SKUs from Oracle EBS R12 and must go live before the Q2 2027 deadline.
2. Item status. The business owner wants Inactive and Obsolete items migrated as Inactive in Fusion so that historical transactions can still be reviewed. The data migration lead noted that the BRD currently excludes them.
3. Duplicates. Exact duplicates are dropped. Same-key rows with different content go to the quarantine list for the business to correct at source.
4. Parent-child items. Child items must reference a parent in the same organization. The loading order for parents and children needs to be agreed with the Fusion consultant.
5. Change control. Any scope or rule change above the approval limit goes to the steering committee.
6. Reconciliation. Row counts must balance at the end of every run and the report goes to the stakeholders before packaging.

## Decisions

- D-1: Change requests above USD 25,000 need steering committee approval.
- D-2: Rejected rows are returned to the business as a correction list.
- D-3: Packaging waits for stakeholder sign-off.

## Key Facts

- FACT approval_limit_usd = 25,000
- FACT inactive_items_in_scope = Yes
- FACT inventory_item_volume = 45,000+
- FACT go_live_deadline = Q2 2027

## Open Items and Actions

- OPEN QUESTION: Should the item category set follow the EBS item class or a new Fusion catalog structure?
- OPEN QUESTION: What is the target cutover downtime window, given the current 72 hours?
- GAP: No agreed rollback plan for a failed item load.
- ACTION: Confirm the parent and child loading order. Owner TBD.
- ACTION: Confirm the list of organizations in the first wave. Owner TBD.
