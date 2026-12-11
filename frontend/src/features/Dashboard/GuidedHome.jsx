import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { AlertCircle, ChevronRight, Loader2, Pause, Play } from "lucide-react";
import { fetchDashboard, fetchGuidedDashboard } from "../../api/dashboard";
import { startStage } from "../../api/process";
import MyDayCard from "../Calendar/MyDayCard";
import { STATE_LABELS, STATE_STYLES, stageChipClass, stageDotClass } from "../../utils/stageColors";
import {
    DashboardSkeleton,
    EmptyState,
    FinancialSummaryCard,
    RecentNotesCard,
    timeAgo,
} from "./DashboardCards";

export default function GuidedHome() {
    const [data, setData] = useState(null);
    const [legacy, setLegacy] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");

    const load = useCallback(async () => {
        setError("");
        try {
            // Tasks, notes and money still come from the original dashboard;
            // if it fails the work sections still render.
            const [guided, rest] = await Promise.all([
                fetchGuidedDashboard(),
                fetchDashboard().catch(() => null),
            ]);
            setData(guided);
            setLegacy(rest);
        } catch {
            setError("Couldn't load the dashboard.");
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => { load(); }, [load]);

    if (loading) return <DashboardSkeleton />;
    if (error || !data) {
        return (
            <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                {error || "Couldn't load the dashboard."}
            </div>
        );
    }

    return (
        <div className="space-y-4 md:space-y-6">
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 md:gap-6">
                <div className="lg:col-span-2 min-w-0 flex flex-col [&>*]:flex-1">
                    <MyDayCard />
                </div>
                <MyTasksCard tasks={legacy?.my_tasks ?? []} />
            </div>

            <PipelineCard pipeline={data.pipeline} />

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 md:gap-6">
                <MyWorkCard myWork={data.my_work} />
                <NeedsAttentionCard attention={data.attention} thresholds={data.thresholds} />
            </div>

            {data.can_view_all && data.workload.length > 0 && (
                <WorkloadCard workload={data.workload} />
            )}

            {legacy && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 md:gap-6 items-start">
                    {data.can_view_all && legacy.financial && <FinancialSummaryCard data={legacy.financial} />}
                    <RecentNotesCard notes={legacy.recent_notes} />
                </div>
            )}
        </div>
    );
}

function Card({ title, action, fixedHeight = false, children }) {
    return (
        <section className={`bg-white rounded-xl shadow-lg border border-gray-200 ${fixedHeight ? "h-[24rem] flex flex-col" : ""}`}>
            <div className="px-4 md:px-6 py-3 border-b border-gray-100 flex items-center justify-between gap-3 shrink-0">
                <h2 className="text-sm font-semibold text-gray-800 uppercase tracking-wider">{title}</h2>
                {action}
            </div>
            <div className={`p-4 md:p-6 ${fixedHeight ? "flex-1 min-h-0 flex flex-col" : ""}`}>{children}</div>
        </section>
    );
}

function CardLink({ to, children }) {
    return (
        <Link to={to} className="inline-flex items-center gap-0.5 text-sm font-medium text-blue-700 hover:underline shrink-0">
            {children}
            <ChevronRight className="w-4 h-4" aria-hidden="true" />
        </Link>
    );
}

function SegmentTabs({ tabs, selected, onSelect, label }) {
    return (
        <div role="tablist" aria-label={label} className="flex flex-wrap gap-2 shrink-0">
            {tabs.map((tab) => {
                const active = tab.id === selected;
                return (
                    <button
                        key={tab.id}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() => onSelect(tab.id)}
                        className={`shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium border whitespace-nowrap ${
                            active ? "bg-gray-900 text-white border-gray-900" : "bg-white text-gray-700 border-gray-200 hover:border-gray-400"
                        }`}
                    >
                        {tab.label}
                        <span className={`text-xs tabular-nums ${active ? "text-gray-300" : tab.count ? "text-gray-500" : "text-gray-300"}`}>
                            {tab.count}
                        </span>
                    </button>
                );
            })}
        </div>
    );
}

function StagePill({ stage }) {
    if (!stage) return null;
    return (
        <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-semibold ring-1 whitespace-nowrap ${stageChipClass(stage.key)}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${stageDotClass(stage.key)}`} aria-hidden="true" />
            {stage.name}
        </span>
    );
}

function WorkItemRow({ item, meta, action }) {
    return (
        <li className="flex items-center gap-3 py-2.5">
            <Link to={`/work-items/${item.id}`} className="min-w-0 flex-1 group">
                <span className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-semibold text-blue-700 group-hover:underline">
                        {item.reference_id || `#${item.id}`}
                    </span>
                    <StagePill stage={item.stage} />
                </span>
                <span className="block text-xs text-gray-600 truncate mt-0.5">
                    {[item.device_name, item.customer_name].filter(Boolean).join(" · ") || item.description || " "}
                </span>
                {meta && <span className="block text-xs mt-0.5">{meta}</span>}
            </Link>
            {action}
        </li>
    );
}

const MY_WORK_TABS = [
    { id: "to_start", state: "pending", label: "To start", empty: "Nothing handed to you." },
    { id: "in_progress", state: "in_progress", label: "In progress", empty: "Nothing in progress." },
    { id: "waiting", state: "waiting", label: "Waiting", empty: "Nothing is waiting." },
];

function MyWorkCard({ myWork }) {
    const navigate = useNavigate();
    const [tab, setTab] = useState(() =>
        (MY_WORK_TABS.find((t) => myWork[t.id].count > 0) || MY_WORK_TABS[0]).id);
    const [startingId, setStartingId] = useState(null);
    const current = MY_WORK_TABS.find((t) => t.id === tab);
    const section = myWork[tab];

    const handleStart = async (item) => {
        setStartingId(item.id);
        try {
            await startStage(item.id);
            navigate(`/work-items/${item.id}`);
        } catch (err) {
            toast.error(err?.detail || "Couldn't start that work item.");
            setStartingId(null);
        }
    };

    return (
        <Card title="My work" fixedHeight action={<CardLink to="/work-items?with=me">All mine</CardLink>}>
            <SegmentTabs
                label="My work"
                selected={tab}
                onSelect={setTab}
                tabs={MY_WORK_TABS.map((t) => ({ id: t.id, label: t.label, count: myWork[t.id].count }))}
            />
            {section.count === 0 ? (
                <EmptyState message={current.empty} />
            ) : (
                <>
                    <ul className="mt-2 flex-1 min-h-0 overflow-y-auto divide-y divide-gray-100">
                        {section.items.map((item) => (
                            <WorkItemRow
                                key={item.id}
                                item={item}
                                meta={tab === "waiting" ? <WaitingMeta item={item} /> : item.due_date && <DueMeta item={item} />}
                                action={tab === "to_start" && (
                                    <button
                                        type="button"
                                        onClick={() => handleStart(item)}
                                        disabled={startingId === item.id}
                                        className="shrink-0 inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-60"
                                    >
                                        {startingId === item.id
                                            ? <Loader2 className="w-4 h-4 animate-spin" />
                                            : <Play className="w-4 h-4" />}
                                        Start
                                    </button>
                                )}
                            />
                        ))}
                    </ul>
                    {section.count > section.items.length && (
                        <div className="pt-2 shrink-0">
                            <CardLink to={`/work-items?with=me&state=${current.state}`}>
                                See all {section.count}
                            </CardLink>
                        </div>
                    )}
                </>
            )}
        </Card>
    );
}

function MyTasksCard({ tasks }) {
    const shown = tasks.slice(0, 5);
    return (
        <section className="bg-white rounded-xl shadow-lg border border-gray-200 flex flex-col">
            <div className="px-4 md:px-6 py-3 md:py-4 border-b border-gray-100 flex items-center justify-between gap-3">
                <h2 className="text-sm font-semibold text-gray-800 uppercase tracking-wider">
                    My tasks <span className="ml-1 text-gray-400 font-normal tabular-nums">{tasks.length}</span>
                </h2>
                <CardLink to="/tasks/my">View all</CardLink>
            </div>
            {tasks.length === 0 ? (
                <EmptyState message="No open tasks." />
            ) : (
            <ul className="flex-1 px-4 md:px-6 py-1 divide-y divide-gray-100">
                {shown.map((task) => {
                    const overdue = task.due_date && isPastDate(task.due_date);
                    return (
                        <li key={task.id}>
                            <Link to={`/tasks/${task.id}`} className="flex items-center justify-between gap-3 py-2 group">
                                <span className="min-w-0 text-sm text-gray-800 truncate group-hover:text-blue-700">
                                    {task.summary || `Task #${task.id}`}
                                    {task.work_item_reference_id && (
                                        <span className="text-xs text-gray-500 ml-2">{task.work_item_reference_id}</span>
                                    )}
                                </span>
                                {task.due_date && (
                                    <span className={`text-xs shrink-0 ${overdue ? "text-red-700 font-medium" : "text-gray-500"}`}>
                                        {overdue ? "Overdue · " : ""}{formatLocalDate(task.due_date)}
                                    </span>
                                )}
                            </Link>
                        </li>
                    );
                })}
            </ul>
            )}
            {tasks.length > shown.length && (
                <p className="px-4 md:px-6 pb-3 text-xs text-gray-500">
                    Showing {shown.length} of {tasks.length}.
                </p>
            )}
        </section>
    );
}

function NeedsAttentionCard({ attention, thresholds }) {
    const tabs = [
        { id: "overdue", label: "Overdue", empty: "Nothing overdue." },
        { id: "waiting_too_long", label: `Waiting ${thresholds.waiting_days}+ days`, empty: "Nothing has been waiting that long." },
        { id: "not_picked_up", label: "Not picked up", empty: "Every handover has been picked up." },
        { id: "no_one_responsible", label: "No one responsible", empty: "Every repair has someone on it." },
    ];
    const [tab, setTab] = useState(() => (tabs.find((t) => attention[t.id].count > 0) || tabs[0]).id);
    const current = tabs.find((t) => t.id === tab);
    const section = attention[tab];

    return (
        <Card title="Needs attention" fixedHeight>
            <SegmentTabs
                label="Needs attention"
                selected={tab}
                onSelect={setTab}
                tabs={tabs.map((t) => ({ id: t.id, label: t.label, count: attention[t.id].count }))}
            />
            {section.count === 0 ? (
                <EmptyState message={current.empty} />
            ) : (
                <>
                    <ul className="mt-2 flex-1 min-h-0 overflow-y-auto divide-y divide-gray-100">
                        {section.items.map((item) => (
                            <WorkItemRow key={item.id} item={item} meta={<AttentionMeta kind={tab} item={item} />} />
                        ))}
                    </ul>
                    {section.count > section.items.length && (
                        <p className="pt-2 shrink-0 text-xs text-gray-500">
                            Showing {section.items.length} of {section.count}.
                        </p>
                    )}
                </>
            )}
        </Card>
    );
}

function AttentionMeta({ kind, item }) {
    if (kind === "overdue") return <DueMeta item={item} />;
    if (kind === "waiting_too_long") return <WaitingMeta item={item} />;
    if (kind === "not_picked_up") {
        return (
            <span className="text-gray-500">
                Handed to {item.responsible?.name || "someone"} {timeAgo(item.stage_entered_at)}
            </span>
        );
    }
    return <StateText item={item} />;
}

function DueMeta({ item }) {
    if (!item.due_date) return <StateText item={item} />;
    if (isPastDate(item.due_date)) {
        return (
            <span className="inline-flex items-center gap-1 text-red-700 font-medium">
                <AlertCircle className="w-3.5 h-3.5" aria-hidden="true" />
                Overdue since {formatLocalDate(item.due_date)}
            </span>
        );
    }
    return <span className="text-gray-500">Due {formatLocalDate(item.due_date)}</span>;
}

function WaitingMeta({ item }) {
    if (!item.pause) return <StateText item={item} />;
    return (
        <span className="inline-flex items-center gap-1 text-amber-800">
            <Pause className="w-3 h-3" aria-hidden="true" />
            Waiting on {item.pause.waiting_on} · {timeAgo(item.pause.since)}
            {item.pause.reason ? ` · ${item.pause.reason}` : ""}
        </span>
    );
}

function StateText({ item }) {
    return (
        <span className={`inline-flex px-1.5 rounded text-[11px] font-semibold ${STATE_STYLES[item.state] ?? "bg-gray-100 text-gray-600"}`}>
            {STATE_LABELS[item.state] ?? item.state}
        </span>
    );
}

function PipelineCard({ pipeline }) {
    const total = pipeline.reduce((sum, s) => sum + s.count, 0);
    return (
        <Card title="Shop pipeline" action={<CardLink to="/work-items">{total} open</CardLink>}>
            {pipeline.length === 0 ? (
                <EmptyState message="No stages configured." />
            ) : (
                <ul className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 md:gap-3">
                    {pipeline.map((stage) => (
                        <li key={stage.key}>
                            <Link
                                to={`/work-items?stage=${encodeURIComponent(stage.key)}`}
                                className="block h-full rounded-lg border border-gray-200 p-3 hover:border-gray-400"
                            >
                                <span className="flex items-center gap-1.5 text-sm font-medium text-gray-700">
                                    <span className={`w-2 h-2 rounded-full ${stageDotClass(stage.key)}`} aria-hidden="true" />
                                    {stage.name}
                                </span>
                                <span className="block text-2xl font-bold text-gray-900 tabular-nums mt-1">{stage.count}</span>
                                <span className="block text-xs mt-0.5 space-x-2">
                                    {stage.overdue > 0 && <span className="text-red-700 font-medium">{stage.overdue} overdue</span>}
                                    {stage.waiting > 0 && <span className="text-amber-800">{stage.waiting} waiting</span>}
                                    {!stage.overdue && !stage.waiting && <span className="text-gray-400">On track</span>}
                                </span>
                            </Link>
                        </li>
                    ))}
                </ul>
            )}
        </Card>
    );
}

const WORKLOAD_SEGMENTS = [
    { key: "pending", label: "not started", bar: "bg-gray-400" },
    { key: "in_progress", label: "in progress", bar: "bg-blue-500" },
    { key: "waiting", label: "waiting", bar: "bg-amber-400" },
];

function WorkloadCard({ workload }) {
    const max = Math.max(...workload.map((w) => w.total), 1);
    return (
        <Card title="Workload by person">
            <ul className="space-y-4">
                {workload.map((person) => (
                    <li key={person.id}>
                        <Link to={`/work-items?with=${person.id}`} className="block group">
                            <span className="flex items-baseline justify-between gap-3">
                                <span className="text-sm font-medium text-gray-800 group-hover:text-blue-700 truncate">{person.name}</span>
                                <span className="text-sm font-semibold text-gray-900 tabular-nums">{person.total}</span>
                            </span>
                            <span className="mt-1 flex h-2 rounded-full bg-gray-100 overflow-hidden" style={{ width: `${(person.total / max) * 100}%` }}>
                                {WORKLOAD_SEGMENTS.map((seg) => person[seg.key] > 0 && (
                                    <span key={seg.key} className={seg.bar} style={{ width: `${(person[seg.key] / person.total) * 100}%` }} />
                                ))}
                            </span>
                            <span className="block mt-1 text-xs text-gray-500">
                                {WORKLOAD_SEGMENTS.filter((seg) => person[seg.key] > 0)
                                    .map((seg) => `${person[seg.key]} ${seg.label}`).join(" · ")}
                            </span>
                        </Link>
                    </li>
                ))}
            </ul>
        </Card>
    );
}

// `new Date("2026-12-05")` parses as UTC midnight, which lands on the 4th in
// negative offsets — build the date in local time instead.
function parseLocalDate(value) {
    const [y, m, d] = String(value).slice(0, 10).split("-").map(Number);
    return new Date(y, m - 1, d);
}

function isPastDate(value) {
    const now = new Date();
    return parseLocalDate(value) < new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function formatLocalDate(value) {
    return parseLocalDate(value).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
