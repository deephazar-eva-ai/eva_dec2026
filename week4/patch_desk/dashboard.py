"""The dashboard, made with Prefab.

It is two-way: every button calls a tool of this server (update_task, create_task, delete_task), and then
refresh_dashboard brings the new numbers. All data lives in the page's state under "d", and components only
refer to it. So text from a file or from the internet is never part of a template: "{{ 1 + 1 }}" in a task's
title is shown as it is, and so is "<script>".
"""

from __future__ import annotations

from prefab_ui.actions import OpenLink, SetState, ShowToast
from prefab_ui.actions.mcp import CallTool, SendMessage
from prefab_ui.app import PrefabApp
from prefab_ui.components import (
    Accordion, AccordionItem, Alert, AlertDescription, AlertTitle, Badge, Button, ButtonGroup, Card, CardContent, CardDescription, CardHeader, CardTitle, Column, DataTable, DataTableColumn,
    Field, FieldTitle, Grid, Heading, Input, Metric, Muted, Ring, Row, Select, SelectOption, Small, Tab, Tabs, Text, Textarea,
)
from prefab_ui.components.charts import BarChart, ChartSeries, PieChart
from prefab_ui.components.control_flow import Else, ForEach, If

from .register import PRIORITIES, STATUSES

COLOURS = {"critical": "#b42318", "high": "#dc6803", "medium": "#2e6fd8", "low": "#7a8699"}
STATUS_COLOURS = {"open": "#dc6803", "in_progress": "#2e6fd8", "blocked": "#b42318", "done": "#1f7a45"}
STATUS_NAMES = {"open": "Open", "in_progress": "In progress", "blocked": "Blocked", "done": "Done"}
SHOW_ERROR = ShowToast("{{ $error }}", variant="error", duration=9000)


def reload():
    return CallTool("refresh_dashboard", on_success=SetState("d", "{{ $result }}"), on_error=SHOW_ERROR)


def change(tool: str, arguments: dict, done: str, *then):
    """Call a tool that changes the register, then show the new numbers. On an error, say it and also reload:
    the usual reason is that somebody else changed the task."""
    return CallTool(tool, arguments=arguments, on_success=[*then, reload(), ShowToast(done, variant="success")], on_error=[SHOW_ERROR, reload()])


def priority_badge(expression: str) -> None:
    Badge(f"{{{{ {expression} }}}}", variant=f"{{{{ {expression} == 'critical' ? 'destructive' : {expression} == 'high' ? 'warning' : {expression} == 'medium' ? 'info' : 'secondary' }}}}")


def build(title: str, tab: str, state: dict) -> PrefabApp:
    initial = {
        "d": state, "page_title": title, "tab": tab, "sel": None, "edit": {}, "confirm": False, "reason": "", "level": "all",
        "new": {"title": "", "software": "", "priority": "medium", "owner": "", "due": "", "note": ""},
    }
    with PrefabApp(title="Clinic patch desk", state=initial, css_class="p-6 max-w-6xl mx-auto") as app:
        with Column(gap=5):
            header()
            with If("d.problem"):
                with Alert(variant="warning", icon="wifi-off"):
                    AlertTitle("The list of threats may be incomplete")
                    AlertDescription("{{ d.problem }}")
            with If("!d.can_write"):
                with Alert(icon="lock"):
                    AlertTitle("Read only")
                    AlertDescription("You can look at everything and change nothing. Turn off Read only in the side panel to make changes.")
            numbers()
            with Tabs(name="tab", value=tab):
                with Tab("Overview", value="overview"):
                    overview()
                with Tab("Clinic", value="clinic"):
                    clinic()
                with Tab("Board", value="board"):
                    board()
                with Tab("Tasks", value="tasks"):
                    tasks()
                with Tab("Threats", value="threats"):
                    threats()
                with Tab("History", value="history"):
                    history()
    return app


def header() -> None:
    with Row(justify="between", align="center", css_class="flex-wrap gap-3"):
        with Column(gap=1):
            Heading("{{ page_title }}", level=2)
            Muted("Updated {{ d.updated }} IST. Exploited vulnerabilities from CISA{{ d.catalogue_date ? ', downloaded ' + d.catalogue_date : '' }}.")
        with Row(gap=2):
            Button("Refresh", icon="refresh-cw", variant="outline", size="sm", on_click=reload())
            Button("Ask the agent what to do first", icon="message-circle", size="sm",
                   on_click=SendMessage("Look at the patch register and tell me which three tasks to do first, and why.",
                                        on_success=ShowToast("The question is in the side panel: press Ask there."), on_error=SHOW_ERROR))


def numbers() -> None:
    with Grid(min_column_width="11rem", gap=4):
        for label, value, about in [
            ("To do", "{{ d.todo }}", "of {{ d.total }} tasks"),
            ("Overdue", "{{ d.overdue }}", "past their due date"),
            ("Critical", "{{ d.critical }}", "still to do"),
            ("Without a task", "{{ d.uncovered }}", "exploited vulnerabilities, 90 days"),
        ]:
            with Card(css_class="p-4"):
                Metric(label=label, value=value, description=about)


def overview() -> None:
    with If("d.total == 0"):
        with Card(css_class="p-6"):
            Text("The register is empty. Open the Threats tab and create the first task, or ask the agent to do it.")
    with Grid(min_column_width="26rem", gap=4):
        with Card():
            with CardHeader():
                CardTitle("Progress")
            with CardContent():
                with Row(gap=6, align="center"):
                    Ring(value="{{ d.done_percent }}", label="{{ d.done_percent }}%", size="lg")
                    with Column(gap=1):
                        Text("{{ d.done }} of {{ d.total }} tasks done")
                        Muted("{{ d.nobody }} without an owner")
        with Card():
            with CardHeader():
                CardTitle("When the work is due")
            with CardContent():
                BarChart(data="{{ d.by_due }}", series=[ChartSeries(data_key="tasks", label="Tasks", color="#2e6fd8")], x_axis="week", height=190, show_legend=False, show_y_axis=False)
        with Card():
            with CardHeader():
                CardTitle("Tasks by priority")
            with CardContent():
                BarChart(data="{{ d.by_priority }}", stacked=True, horizontal=True, x_axis="priority", height=220,
                         series=[ChartSeries(data_key=s, label=STATUS_NAMES[s], color=STATUS_COLOURS[s]) for s in STATUSES])
        with Card():
            with CardHeader():
                CardTitle("Who has the work")
            with CardContent():
                with If("d.todo > 0"):
                    PieChart(data="{{ d.by_owner }}", data_key="tasks", name_key="owner", inner_radius=45, height=220)
                with Else():
                    Muted("Nothing to do.")
    with Card(css_class="mt-4"):
        with CardHeader():
            CardTitle("Exploited vulnerabilities in the clinic's software, last 90 days")
            CardDescription("Attackers are using these now. The clinic is possibly affected until each product is updated.")
        with CardContent():
            with If("d.threat_chart.length > 0"):
                BarChart(data="{{ d.threat_chart }}", stacked=True, x_axis="software", height=240, show_y_axis=False, series=[
                    ChartSeries(data_key="uncovered", label="No task yet", color=COLOURS["critical"]), ChartSeries(data_key="covered", label="Has a task", color="#1f7a45")])
            with Else():
                Muted("None found.")


def save_or_saved(fields: tuple[str, ...]) -> None:
    """A button that makes a task of this item, or the number of the task it already has."""
    with If("$item.task"):
        Badge("In the register: {{ $item.task }}", variant="success")
    with Else():
        with If("d.can_write"):
            Button("Create a task", icon="plus", size="sm", css_class="self-start", on_click=change("create_task", {k: f"{{{{ $item.new_task.{k} }}}}" for k in fields}, "Created"))


def clinic() -> None:
    """What the clinic app found. The page's host fills d.clinic (clinic_agent/clinic_view.py)."""
    with If("!d.clinic.connected"):
        with Alert(icon="plug"):
            AlertTitle("The clinic app is not connected")
            AlertDescription("{{ d.clinic.problem }}")
    with Else():
        with Column(gap=5):
            with If("d.clinic.problem"):
                with Alert(variant="warning", icon="wifi-off"):
                    AlertTitle("Not everything could be read from the clinic app")
                    AlertDescription("{{ d.clinic.problem }}")
            with Grid(min_column_width="11rem", gap=4):
                for label, value, about in [("Do now", "{{ d.clinic.now }}", "things the clinic app found"), ("This week", "{{ d.clinic.week }}", "to do after those"),
                                            ("This month", "{{ d.clinic.month }}", "can wait a little")]:
                    with Card(css_class="p-4"):
                        Metric(label=label, value=value, description=about)
                with If("d.clinic.backup"):
                    with Card(css_class="p-4"):
                        with Column(gap=2):
                            Muted("Backups")
                            Badge("{{ d.clinic.backup_ok ? 'In order' : 'Needs attention' }}", variant="{{ d.clinic.backup_ok ? 'success' : 'destructive' }}")
                            Muted("{{ d.clinic.backup }}")
            with If("d.clinic.updates.length > 0"):
                Heading("Devices that need an update", level=3)
                Muted("The clinic app compared the versions. {{ d.clinic.devices_checked }} devices checked.")
                with Grid(min_column_width="22rem", gap=4):
                    with ForEach("d.clinic.updates"):
                        with Card(css_class="p-4"):
                            with Column(gap=2):
                                with Row(justify="between", align="center", css_class="gap-2"):
                                    Text("{{ $item.software }}", css_class="font-semibold break-words")
                                    Badge("{{ $item.where }}", variant="secondary")
                                Text("{{ $item.versions }}{{ $item.to ? ' → ' + $item.to + ' or later' : '' }}", css_class="font-mono text-sm break-words")
                                with Row(gap=2, css_class="flex-wrap"):
                                    Badge("{{ $item.state }}", variant="{{ $item.sure ? 'destructive' : 'warning' }}")
                                    with If("$item.ransomware"):
                                        Badge("Used for ransomware", variant="destructive")
                                Muted("Looked after by: {{ $item.owner }}")
                                save_or_saved(("title", "software", "priority", "owner", "cve_ids", "note"))
            with Row(justify="between", align="center", css_class="flex-wrap gap-3"):
                Heading("What to do first", level=3)
                with ButtonGroup(aria_label="Which actions to show"):
                    for level, label in (("all", "All"), ("now", "Now"), ("this_week", "This week"), ("this_month", "This month")):
                        Button(label, size="sm", variant=f"{{{{ level == '{level}' ? 'default' : 'outline' }}}}", on_click=SetState("level", level))
            Muted("In the clinic app's own order, read {{ d.clinic.checked }}.")
            with If("d.clinic.actions.length == 0"):
                Text("Nothing was found by these checks. That does not prove that the clinic is safe.")
            with ForEach("d.clinic.actions"):
                with If("level == 'all' || level == $item.level"):
                    with Card(css_class="p-4"):
                        with Column(gap=2):
                            with Row(gap=2, align="center", css_class="flex-wrap"):
                                Badge("{{ $item.level_text }}", variant="{{ $item.level == 'now' ? 'destructive' : $item.level == 'this_week' ? 'warning' : 'info' }}")
                                Text("{{ $item.what }}", css_class="font-semibold break-words")
                            Text("{{ $item.why }}", css_class="text-sm break-words")
                            Muted("{{ $item.page }}{{ $item.rule ? ' · ' + $item.rule : '' }}{{ $item.who ? ' · ' + $item.who : '' }}{{ $item.due_text ? ' · ' + $item.due_text : '' }}",
                                  css_class="{{ $item.overdue ? 'text-destructive' : '' }}")
                            with If("$item.points.length + $item.steps.length > 0"):
                                with Accordion(collapsible=True):
                                    with AccordionItem("How to do it"):
                                        with Column(gap=1):
                                            with ForEach("$item.points"):
                                                Text("• {{ $item }}", css_class="text-sm break-words")
                                            with ForEach("$item.steps"):
                                                Text("{{ $index + 1 }}. {{ $item }}", css_class="text-sm break-words")
                            with Row(gap=2, align="center"):
                                save_or_saved(("title", "software", "priority", "owner", "due_date", "cve_ids", "note"))
                                Button("Ask the agent", icon="message-circle", size="sm", variant="outline", on_click=SendMessage(
                                    "Help me with this from the clinic app: {{ $item.what }}. What exactly do I do, and what do I need for it?",
                                    on_success=ShowToast("The question is in the side panel: press Ask there."), on_error=SHOW_ERROR))
            with ForEach("d.clinic.notes"):
                Muted("{{ $item }}")


def board() -> None:
    with Grid(min_column_width="15rem", gap=4):
        for status in STATUSES:
            with Column(gap=3):
                with Row(justify="between", align="center"):
                    Text(STATUS_NAMES[status], css_class="font-semibold")
                    Badge(f"{{{{ d.board.{status}.length }}}}", variant="secondary")
                with ForEach(f"d.board.{status}"):
                    with Card(css_class="p-3"):
                        with Column(gap=2):
                            with Row(justify="between", align="center"):
                                Small("{{ $item.id }}")
                                priority_badge("$item.priority")
                            Text("{{ $item.title }}", css_class="break-words")
                            Muted("{{ $item.owner }} · {{ $item.due_text }}", css_class="{{ $item.overdue ? 'text-destructive' : '' }}")
                            with If("d.can_write"):
                                with Row(gap=2, css_class="flex-wrap"):
                                    for to, label in {"open": [("in_progress", "Start"), ("done", "Done")], "in_progress": [("done", "Done"), ("blocked", "Blocked")],
                                                      "blocked": [("in_progress", "Continue")], "done": [("open", "Open again")]}[status]:
                                        Button(label, size="xs", variant="outline", aria_label=f"{label}: {{{{ $item.id }}}}", on_click=change(
                                            "update_task", {"task_id": "{{ $item.id }}", "status": to, "expected_version": "{{ $item.version }}"}, f"Moved to {STATUS_NAMES[to]}"))


def table(rows: str, page_size: int, **options) -> None:
    """Pages only when they are needed: a paginated table keeps the height of a full page."""
    with If(f"{rows}.length > {page_size}"):
        DataTable(rows=f"{{{{ {rows} }}}}", search=True, paginated=True, page_size=page_size, **options)
    with Else():
        DataTable(rows=f"{{{{ {rows} }}}}", search=True, **options)


def tasks() -> None:
    choose = [SetState("sel", "{{ $event }}"), SetState("confirm", False), SetState("reason", ""),
              SetState("edit", {"status": "{{ $event.status }}", "priority": "{{ $event.priority }}", "owner": "{{ $event.owner_raw }}", "due": "{{ $event.due_date }}", "note": ""})]
    # An open task takes the place of the list. The table remembers its selected row and ignores a second click on it,
    # so it must be a new table when the list comes back.
    with If("sel"):
        details()
    with Else():
        with Column(gap=4):
            Muted("Select a row to see the whole task and change it.")
            table("d.tasks", 10, on_row_click=choose, search_placeholder="Search tasks", columns=[
                DataTableColumn(key="id", header="Id", sortable=True), DataTableColumn(key="title", header="Task", sortable=True, max_width="22rem", cell_class="whitespace-normal break-words"),
                DataTableColumn(key="software", header="Software", sortable=True), DataTableColumn(key="priority", header="Priority", sortable=True),
                DataTableColumn(key="status_text", header="Status", sortable=True), DataTableColumn(key="owner", header="Owner", sortable=True),
                DataTableColumn(key="due_date", header="Due", sortable=True), DataTableColumn(key="due_text", header="", sortable=False)])
            with If("d.can_write"):
                new_task()


def choice(name: str, options, names=None) -> None:
    with Select(name=name):
        for o in options:
            SelectOption(names[o] if names else o.capitalize(), value=o)


def details() -> None:
    with Card():
        with CardHeader():
            CardTitle("{{ sel.id }}: {{ sel.title }}")
            CardDescription("{{ sel.software }} · {{ sel.cve_text }}")
        with CardContent():
            with Column(gap=4):
                with If("sel.source_url"):
                    Button("Open the advisory", icon="external-link", variant="link", size="sm", css_class="self-start px-0", on_click=OpenLink("{{ sel.source_url }}"))
                with ForEach("sel.notes"):
                    Muted("{{ $item.at }}: {{ $item.text }}")
                with If("d.can_write"):
                    with Grid(min_column_width="11rem", gap=3):
                        with Field():
                            FieldTitle("Status")
                            choice("edit.status", STATUSES, STATUS_NAMES)
                        with Field():
                            FieldTitle("Priority")
                            choice("edit.priority", PRIORITIES)
                        with Field():
                            FieldTitle("Owner")
                            Input(name="edit.owner", max_length=60)
                        with Field():
                            FieldTitle("Due date")
                            # Not DatePicker: it gives midnight in UTC, which is the day before in India.
                            Input(name="edit.due", input_type="date")
                    with Field():
                        FieldTitle("Add a note")
                        Textarea(name="edit.note", rows=2, max_length=500)
                    with Row(gap=2):
                        Button("Save", icon="check", on_click=change("update_task", {
                            "task_id": "{{ sel.id }}", "status": "{{ edit.status }}", "priority": "{{ edit.priority }}", "owner": "{{ edit.owner }}",
                            "due_date": "{{ edit.due }}", "note": "{{ edit.note }}", "expected_version": "{{ sel.version }}"}, "Saved", SetState("sel", None)))
                        Button("Back to the list", variant="outline", on_click=SetState("sel", None))
                        Button("Delete…", variant="ghost", css_class="text-destructive", on_click=SetState("confirm", True))
                    with If("confirm"):
                        with Alert(variant="destructive", icon="trash-2"):
                            AlertTitle("Delete {{ sel.id }} for ever?")
                            AlertDescription("If the work is finished, set the status to Done instead. The history keeps your reason.")
                        with Row(gap=2):
                            Input(name="reason", placeholder="Why? (needed)", max_length=300, aria_label="Reason for deleting")
                            Button("Delete", variant="destructive", disabled="{{ reason.length < 5 }}", on_click=change(
                                "delete_task", {"task_id": "{{ sel.id }}", "reason": "{{ reason }}", "expected_version": "{{ sel.version }}"}, "Deleted", SetState("sel", None), SetState("confirm", False)))
                            Button("Keep it", variant="outline", on_click=SetState("confirm", False))
                with Else():
                    with Row(gap=2):
                        Button("Back to the list", variant="outline", on_click=SetState("sel", None))


def new_task() -> None:
    with Card():
        with CardHeader():
            CardTitle("New task")
        with CardContent():
            with Column(gap=3):
                with Grid(min_column_width="15rem", gap=3):
                    with Field():
                        FieldTitle("What must be done")
                        Input(name="new.title", max_length=120, placeholder="Update the front-desk printer")
                    with Field():
                        FieldTitle("Software or device")
                        Input(name="new.software", max_length=80, placeholder="Front-desk printer")
                    with Field():
                        FieldTitle("Priority")
                        choice("new.priority", PRIORITIES)
                    with Field():
                        FieldTitle("Owner")
                        Input(name="new.owner", max_length=60)
                Button("Create the task", icon="plus", css_class="self-start", disabled="{{ new.title.length < 5 || new.software.length < 2 }}", on_click=change(
                    "create_task", {"title": "{{ new.title }}", "software": "{{ new.software }}", "priority": "{{ new.priority }}", "owner": "{{ new.owner }}"}, "Created",
                    SetState("new", {"title": "", "software": "", "priority": "medium", "owner": "", "due": "", "note": ""})))


def threats() -> None:
    with Column(gap=3):
        Muted("Live from the CISA catalogue. The catalogue does not know which versions the clinic has: check, update, then mark the task as done.")
        with Grid(min_column_width="22rem", gap=4):
            with ForEach("d.threats"):
                with Card(css_class="p-4"):
                    with Column(gap=2):
                        with Row(justify="between", align="center"):
                            Text("{{ $item.software }}", css_class="font-semibold")
                            Badge("{{ $item.state == 'clear' ? 'Nothing found' : $item.state == 'covered' ? 'Has a task' : $item.uncovered + ' without a task' }}",
                                  variant="{{ $item.state == 'open' ? 'destructive' : $item.state == 'covered' ? 'success' : 'secondary' }}")
                        Muted("{{ $item.where }}{{ $item.newest ? ' · newest ' + $item.newest : '' }}")
                        with If("$item.ransomware > 0"):
                            Badge("Used for ransomware", variant="destructive")
                        Text("{{ $item.what }}", css_class="text-sm break-words")
                        with Row(gap=2):
                            with If("$item.state == 'open' && d.can_write"):
                                Button("Create a task", icon="plus", size="sm", on_click=change("create_task", {
                                    k: f"{{{{ $item.new_task.{k} }}}}" for k in ("title", "software", "priority", "owner", "cve_ids", "source_url")}, "Created"))
                            with If("$item.advisory"):
                                Button("Advisory", icon="external-link", size="sm", variant="outline", on_click=OpenLink("{{ $item.advisory }}"))


def history() -> None:
    with Column(gap=3):
        with If("d.history.length == 0"):
            Muted("Nothing has happened yet.")
        table("d.history", 15, columns=[
            DataTableColumn(key="at", header="When", sortable=True), DataTableColumn(key="id", header="Task", sortable=True), DataTableColumn(key="action", header="What", sortable=True),
            DataTableColumn(key="title", header="Title", cell_class="whitespace-normal break-words"), DataTableColumn(key="detail", header="Details", cell_class="whitespace-normal break-words")])
