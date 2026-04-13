
---

## PART 2: JIRA (50 Queries — skip delete)

> **All Jira queries are LIVE.** Every search hits the Jira REST API v2 at
> `https://your-jira-instance.atlassian.net` in real-time. Results are scoped to YOUR
> user by default (assignee=currentUser() OR reporter=currentUser()) unless full access is granted.

---

### 2.1 Project and Issue Management (10 queries — skip delete)

---

**Q1: Create a new project in Jira for the upcoming release.**

> ⚠ **Admin operation — not available via ChatOps.** Use Jira Admin → Projects → Create Project.
> Project creation requires Jira System Administrator role.

---

**Q2: List all issues in a specific project.**

**You type:**
```
jql: project = TPCE
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix → JQL search mode
   → calls search_issues(jql="project = TPCE", max_results=20, user_scoped=True)
      → POST /rest/api/2/search       ← LIVE Jira API
        body: { "jql": "(project = TPCE) AND (assignee = currentUser()
                         OR reporter = currentUser())",
                "maxResults": 20,
                "fields": ["summary","status","priority","assignee","issuetype"] }
      → Returns matching issues (scoped to YOUR tickets)
```

**You get back (real-time data):**
```markdown
### Jira Search Results — 15 issues

| Key       | Summary                         | Status      | Priority | Assignee |
| :---      | :---                            | :---        | :---     | :---     |
| TPCE-456  | Fix login timeout               | In Progress | High     | Mahadeer |
| TPCE-445  | Update deployment docs          | To Do       | Medium   | Mahadeer |
| TPCE-432  | DB migration script for v2.1    | Done        | High     | Mahadeer |
| TPCE-421  | API endpoint returns 500        | In Review   | Critical | Mahadeer |
```

---

**Q3: Create a new issue in a specific project (Bug, Story, Task, Epic).**

**You type:**
```
create bug in TPCE: Login page not loading after deployment
```

**What happens behind the scenes:**
```
Router detects: "CREATE" + "BUG/TASK/STORY" + "IN" + project key
   → Parses: project="TPCE", summary="Login page not loading after deployment",
             issue_type="Bug", priority="Medium" (default)
   → calls create_issue(project="TPCE", summary="...", issue_type="Bug")
      → POST /rest/api/2/issue        ← LIVE Jira API
        body: { "fields": { "project": {"key": "TPCE"},
                "summary": "Login page not loading after deployment",
                "issuetype": {"name": "Bug"},
                "priority": {"name": "Medium"} } }
      → Boss alert email sent (create operation logged)
```

**You get back (real-time data):**
```markdown
✅ **Issue Created Successfully!**

| Field       | Value                                        |
| :---        | :---                                         |
| **Key**     | TPCE-789                                     |
| **Type**    | Bug                                          |
| **Summary** | Login page not loading after deployment      |
| **Priority**| Medium                                       |
| **URL**     | https://your-jira-instance.atlassian.net/browse/TPCE-789 |
```

---

**Q4: Search for all open issues assigned to a specific user.**

**You type:**
```
my open tickets
```

**What happens behind the scenes:**
```
Router detects: "MY" + "TICKET/ISSUE/TASK" + "OPEN"
   → calls get_my_issues(status="open")
      → Builds JQL: (assignee = currentUser() OR reporter = currentUser())
                     AND status NOT IN ("Done", "Closed", "Resolved")
      → POST /rest/api/2/search       ← LIVE
```

**You get back (real-time data):**
```markdown
### My Open Issues — 8 tickets

| Key       | Summary                         | Status      | Priority | Assignee |
| :---      | :---                            | :---        | :---     | :---     |
| TPCE-456  | Fix login timeout               | In Progress | High     | Mahadeer |
| TPCE-445  | Update deployment docs          | To Do       | Medium   | Mahadeer |
| TPCE-421  | API endpoint returns 500        | In Review   | Critical | Mahadeer |
```

---

**Q5: Search for issues with a specific label or component.**

**You type:**
```
jql: labels = deployment
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql="labels = deployment", user_scoped=True)
      → Appends user scope: AND (assignee=currentUser() OR reporter=currentUser())
      → POST /rest/api/2/search       ← LIVE
```

**You get back (real-time):** Issues with "deployment" label, scoped to your tickets.

---

**Q6: Find issues that are blocking the release or deployment process.**

**You type:**
```
jql: priority = Blocker AND status != Done
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql="priority = Blocker AND status != Done")
      → POST /rest/api/2/search       ← LIVE
      → Returns all unresolved Blocker issues (scoped to you)
```

**You get back (real-time):** All blocker-priority issues still open — these are your release gates.

---

**Q7: Assign an issue to a different user.**

> ⚠ **Field update — not available via ChatOps.** Open the ticket in Jira and change the assignee field.
> The AI can show you the ticket: type `TPCE-456` to view it.

---

**Q8: Link two issues together as a blocker or dependency.**

> ⚠ **Issue linking — use Jira UI.** Go to issue → Link → select relationship type.

---

**Q9: Search for issues in a specific version or sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql="sprint in openSprints()")  ← LIVE
   → Returns all issues in currently active sprints (scoped to you)
```

**You get back (real-time):** All your issues in the current active sprint with status.

---

**Q10: Bulk edit a set of issues to change their priority or assignee.**

> ⚠ **Bulk operations — use Jira UI.** Search → select issues → Bulk Change.

---

### 2.2 Issue Transitions and Updates (10 queries)

---

**Q11: Transition an issue to the next stage of the workflow.**

> ⚠ **Workflow transition — use Jira UI.** Open ticket → click status dropdown.
> The AI can show current status: type `TPCE-456`.

---

**Q12: Set a due date for a specific issue.**

> ⚠ **Field update — use Jira UI.** Edit issue → Due Date field.

---

**Q13: Mark an issue as resolved and provide a resolution note.**

> ⚠ **Workflow transition — use Jira UI.** Click "Resolve" on the issue.

---

**Q14: Reopen a previously closed issue.**

> ⚠ **Workflow transition — use Jira UI.**

---

**Q15: Change the priority of an issue to high or critical.**

> ⚠ **Field update — use Jira UI.** Edit issue → Priority field.

---

**Q16: Add a comment to an issue regarding progress or blockers.**

> ⚠ **Comment — use Jira UI.** Open issue → Comment section → Add.

---

**Q17: Assign a label to an issue.**

> ⚠ **Label update — use Jira UI.** Edit issue → Labels field.

---

**Q18: Create a sub-task for an existing issue.**

**You type:**
```
create task in TPCE: Write unit tests for login module
```

**What happens behind the scenes:**
```
Router detects: "CREATE" + "TASK" + "IN" + project
   → calls create_issue(project="TPCE", summary="...", issue_type="Task")
      → POST /rest/api/2/issue        ← LIVE
      → Boss alert sent
```

**You get back (real-time):** New task created with key, URL, and confirmation. Sub-task linking to parent must be done in Jira UI.

---

**Q19: Set an issue's epic link or story points for agile tracking.**

> ⚠ **Field update — use Jira UI.** Edit issue → Epic Link / Story Points fields.

---

**Q20: Move an issue to a different project.**

> ⚠ **Move operation — use Jira UI.** Issue → Move Issue wizard.

---

### 2.3 Sprint and Backlog Management (10 queries)

---

**Q21: Create a new sprint and assign issues to it.**

> ⚠ **Sprint creation — requires Board Admin.** Use Jira Board → Create Sprint.

---

**Q22: Search for all issues in a sprint by status.**

**You type:**
```
jql: sprint in openSprints() AND status = "In Progress"
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql='sprint in openSprints() AND status = "In Progress"')
      → POST /rest/api/2/search       ← LIVE
      → Returns in-progress issues in current sprint (scoped to you)
```

**You get back (real-time):** Only in-progress issues from the active sprint.

---

**Q23: View the backlog for a specific project.**

**You type:**
```
jql: project = TPCE AND sprint is EMPTY AND status != Done
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql="project = TPCE AND sprint is EMPTY AND status != Done")
      → POST /rest/api/2/search       ← LIVE
      → Returns unsprinted, open issues = backlog
```

**You get back (real-time):** All backlog items (not in any sprint, not done).

---

**Q24: Move issues from the backlog into an active sprint.**

> ⚠ **Sprint planning — use Jira Board.** Drag issues from Backlog into Sprint.

---

**Q25: Complete a sprint and move unfinished issues to the backlog.**

> ⚠ **Sprint completion — use Jira Board.** Click "Complete Sprint" button.

---

**Q26: View burndown charts for a specific sprint.**

> ⚠ **Charts — visual Jira feature.** Board → Reports → Burndown Chart.

---

**Q27: Reassign issues from a sprint backlog to another sprint.**

> ⚠ **Sprint reassignment — use Jira Board.** Drag issues between sprints.

---

**Q28: Check the status of all issues for the current sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   → calls search_issues(jql="sprint in openSprints()")  ← LIVE
```

**You get back (real-time):** Full list of sprint issues with current status — To Do, In Progress, In Review, Done.

---

**Q29: Search for issues in a release candidate version.**

**You type:**
```
jql: fixVersion = "2.1.0"
```

**What happens behind the scenes:**
```
   → calls search_issues(jql='fixVersion = "2.1.0"')     ← LIVE
   → Returns all issues targeted for v2.1.0 release
```

**You get back (real-time):** Issues in the 2.1.0 release with status breakdown.

---

**Q30: Create a sprint retrospective task for the team.**

**You type:**
```
create task in TPCE: Sprint 15 Retrospective - Action Items
```

**What happens behind the scenes:**
```
   → calls create_issue(project="TPCE", summary="Sprint 15 Retrospective - Action Items",
                         issue_type="Task")
      → POST /rest/api/2/issue        ← LIVE
      → Boss alert sent
```

**You get back (real-time):** New task created with key and URL.

---

### 2.4 Reporting and Metrics (10 queries)

---

**Q31: Generate a report for the current sprint's progress.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="sprint in openSprints()")  ← LIVE
   → Returns all sprint issues — count by status gives progress:
     Done=X, In Progress=Y, To Do=Z
```

**You get back (real-time):** Sprint issue list — manually count Done/In Progress/To Do for progress ratio.

---

**Q32: Track the number of issues resolved versus created in the sprint.**

**You type:**
```
jql: sprint in openSprints() AND status = Done
```
Then:
```
jql: sprint in openSprints() AND created >= startOfSprint()
```

**What happens behind the scenes:**
```
   → Two LIVE Jira API calls:
     1. Count of Done issues = resolved
     2. Count of recently created = new additions
   → Compare: if created > resolved → sprint scope creep
```

**You get back (real-time):** Two result sets — compare counts for sprint velocity analysis.

---

**Q33: Generate a velocity chart for a specific team or project.**

> ⚠ **Charts — visual Jira feature.** Board → Reports → Velocity Chart.

---

**Q34: Create a report showing the number of overdue issues.**

**You type:**
```
jql: due < now() AND status != Done
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="due < now() AND status != Done")  ← LIVE
   → Returns issues past their due date that are still open
```

**You get back (real-time):** All overdue issues — these need immediate attention.

---

**Q35: Track the average resolution time of issues over the last 30 days.**

**You type:**
```
jql: resolved >= -30d AND status = Done
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="resolved >= -30d AND status = Done")  ← LIVE
   → Returns recently resolved issues with created/resolved dates
   → Calculate: resolved_date - created_date = resolution time per issue
```

**You get back (real-time):** List of resolved issues — analyze created vs resolved dates for avg resolution time.

---

**Q36: Generate a cumulative flow diagram for your project's workflow.**

> ⚠ **Charts — visual Jira feature.** Board → Reports → Cumulative Flow.

---

**Q37: Create a report comparing planned vs actual effort for a sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
   → calls search_issues() → returns issues with story_points field  ← LIVE
   → Sum story points by status: Done points = actual, total points = planned
```

**You get back (real-time):** Issue list with story points. Sum Done points vs total for planned/actual comparison.

---

**Q38: Generate a report on the open issues of a specific project.**

**You type:**
```
jql: project = TPCE AND status != Done
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="project = TPCE AND status != Done")  ← LIVE
   → Returns all open issues sorted by priority
```

**You get back (real-time):** All open issues for the project with status, priority, and assignee.

---

**Q39: Create a pie chart showing the distribution of issue priorities.**

> ⚠ **Charts — visual Jira feature.** Use Jira Gadgets or Dashboard.

---

**Q40: Generate an SLA compliance report for critical issues.**

**You type:**
```
jql: priority = Critical AND resolved >= -30d
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="priority = Critical AND resolved >= -30d")  ← LIVE
   → Returns critical issues with resolution dates for SLA comparison
```

**You get back (real-time):** Critical issues with timestamps — compare against SLA targets.

---

### 2.5 Advanced Search and Filters (10 queries)

---

**Q41: Search for unresolved issues assigned to a specific team.**

**You type:**
```
jql: resolution is EMPTY AND project = TPCE
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="resolution is EMPTY AND project = TPCE")  ← LIVE
```

**You get back (real-time):** All unresolved issues in the project.

---

**Q42: Create a custom filter to show issues by priority.**

**You type:**
```
jql: priority = High AND status != Done
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="priority = High AND status != Done")  ← LIVE
```

**You get back (real-time):** All high-priority open issues.

---

**Q43: Search for issues within a specific project and release version.**

**You type:**
```
jql: project = TPCE AND fixVersion = "2.1.0"
```

**What happens behind the scenes:**
```
   → calls search_issues()            ← LIVE — project + version filter
```

**You get back (real-time):** Issues targeted for the specific release version.

---

**Q44: Use JQL to find issues by custom fields.**

**You type:**
```
jql: "Environment" = "Production"
```

**What happens behind the scenes:**
```
   → calls search_issues(jql='"Environment" = "Production"')  ← LIVE
   → Custom field search via JQL
```

**You get back (real-time):** Issues where the custom Environment field = Production.

---

**Q45: Create a filter to track issues related to a specific epic.**

**You type:**
```
jql: "Epic Link" = TPCE-100
```

**What happens behind the scenes:**
```
   → calls search_issues(jql='"Epic Link" = TPCE-100')  ← LIVE
```

**You get back (real-time):** All stories/tasks linked to the TPCE-100 epic.

---

**Q46: Find all issues that are linked to a specific issue.**

**You type:**
```
jql: issuekey in linkedIssues(TPCE-100)
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="issuekey in linkedIssues(TPCE-100)")  ← LIVE
   → Returns blockers, duplicates, related issues linked to TPCE-100
```

**You get back (real-time):** All linked issues with their link type.

---

**Q47: Use JQL to find issues that have not been updated in the last week.**

**You type:**
```
jql: updated <= -7d AND status != Done
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="updated <= -7d AND status != Done")  ← LIVE
   → Returns stale issues — not touched in 7+ days
```

**You get back (real-time):** Stale issues needing attention.

---

**Q48: Search for all issues assigned to a particular component.**

**You type:**
```
jql: component = "Backend API"
```

**What happens behind the scenes:**
```
   → calls search_issues(jql='component = "Backend API"')  ← LIVE
```

**You get back (real-time):** All Backend API component issues.

---

**Q49: Create a JQL filter for issues that are waiting for review.**

**You type:**
```
jql: status = "In Review"
```

**What happens behind the scenes:**
```
   → calls search_issues(jql='status = "In Review"')  ← LIVE
```

**You get back (real-time):** All issues currently in review stage.

---

**Q50: Search for issues based on a specific time period.**

**You type:**
```
jql: created >= -30d
```

**What happens behind the scenes:**
```
   → calls search_issues(jql="created >= -30d")  ← LIVE
   → Returns issues created in the last 30 days
```

**You get back (real-time):** Recently created issues with creation dates.
