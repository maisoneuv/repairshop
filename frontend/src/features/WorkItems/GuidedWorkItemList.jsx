import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
    AlertCircle,
    ArrowDown,
    ArrowUp,
    Inbox,
    Loader2,
    Pause,
    Search,
    SlidersHorizontal,
    X,
} from "lucide-react";
import { fetchAllGuidedWork } from "../../api/process";
import { fetchProcessTemplates, fetchStages } from "../../api/processConfig";
import { useUser } from "../../context/UserContext";
import { STATE_LABELS, STATE_STYLES, stageChipClass, stageDotClass } from "../../utils/stageColors";

const ALL_OPEN = "";

const STATE_FILTERS = [
    { value: "", label: "Any state" },
    { value: "pending", label: "Not started" },
    { value: "in_progress", label: "In progress" },
    { value: "waiting", label: "Waiting" },
];

const SORTS = [
    { value: "created", label: "Newest first", dir: "desc" },
    { value: "due", label: "Due date", dir: "asc" },
    { value: "stage", label: "Stage", dir: "asc" },
    { value: "ref", label: "RMA number", dir: "desc" },
];

const ROLE_LABELS = { owner: "Owner", technician: "Technician" };

const UNASSIGNED = "none";

export default function GuidedWorkItemList() {
    const { employee } = useUser();
    const navigate = useNavigate();
    const [searchParams, setSearchParams] = useSearchParams();
    const [stages, setStages] = useState([]);
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [filtersOpen, setFiltersOpen] = useState(false);

    const stageFilter = searchParams.get("stage") || ALL_OPEN;
    const stateFilter = searchParams.get("state") || "";
    // The side nav's "My Work Items" link still sends ?view=my.
    const withFilter = searchParams.get("with") || (searchParams.get("view") === "my" ? "me" : "");
    const ownerFilter = searchParams.get("owner") || "";
    const query = searchParams.get("q") || "";
    const sortKey = searchParams.get("sort") || "created";
    const sortDir = searchParams.get("dir") || SORTS.find((s) => s.value === sortKey)?.dir || "desc";

    const updateParams = useCallback((changes) => {
        const next = new URLSearchParams(searchParams);
        next.delete("view");
        Object.entries(changes).forEach(([key, value]) => {
            if (value) next.set(key, value);
            else next.delete(key);
        });
        setSearchParams(next, { replace: true });
    }, [searchParams, setSearchParams]);

    useEffect(() => {
        let cancelled = false;
        (async () => {
            try {
                const templates = await fetchProcessTemplates();
                const template = templates.find((t) => t.is_default) || templates[0];
                if (!template) return;
                const rows = await fetchStages(template.id);
                if (!cancelled) setStages([...rows].sort((a, b) => a.order - b.order));
            } catch (err) {
                console.error("Failed to load stages:", err);
            }
        })();
        return () => { cancelled = true; };
    }, []);

    const terminalKeys = useMemo(
        () => new Set(stages.filter((s) => s.is_terminal).map((s) => s.key)),
        [stages],
    );
    const showingClosed = terminalKeys.has(stageFilter);

    useEffect(() => {
        let cancelled = false;
        setLoading(true);
        setError("");
        fetchAllGuidedWork({ scope: showingClosed ? "closed" : "open" })
            .then((data) => { if (!cancelled) setItems(data || []); })
            .catch((err) => {
                if (cancelled) return;
                setError(err?.response?.status === 403
                    ? "You don't have permission to see work items."
                    : "Couldn't load work items.");
                setItems([]);
            })
            .finally(() => { if (!cancelled) setLoading(false); });
        return () => { cancelled = true; };
    }, [showingClosed]);

    // Stages may not have loaded (or failed); fall back to whatever stages the
    // rows themselves are sitting in so the chips still work.
    const stageList = useMemo(() => {
        if (stages.length) return stages;
        const seen = new Map();
        items.forEach((i) => { if (i.stage && !seen.has(i.stage.key)) seen.set(i.stage.key, i.stage); });
        return [...seen.values()].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
    }, [stages, items]);

    const ownerOptions = useMemo(
        () => personOptions(items, "owner", employee, "All owners"),
        [items, employee],
    );
    const withOptions = useMemo(
        () => personOptions(items, "responsible", employee, "Anyone"),
        [items, employee],
    );

    const matchesNonStageFilters = useCallback((item) => {
        if (stateFilter && item.state !== stateFilter) return false;
        if (!matchesPerson(item.owner, ownerFilter, employee)) return false;
        if (!matchesPerson(item.responsible, withFilter, employee)) return false;
        if (query) {
            const haystack = [
                item.reference_id, item.customer_name, item.device_name,
                item.device_category_name, item.description,
            ].filter(Boolean).join(" ").toLowerCase();
            if (!haystack.includes(query.trim().toLowerCase())) return false;
        }
        return true;
    }, [stateFilter, ownerFilter, withFilter, query, employee]);

    const baseItems = useMemo(() => items.filter(matchesNonStageFilters), [items, matchesNonStageFilters]);

    const stageCounts = useMemo(() => {
        const counts = {};
        baseItems.forEach((i) => {
            const key = i.stage?.key;
            if (key) counts[key] = (counts[key] || 0) + 1;
        });
        return counts;
    }, [baseItems]);

    const visibleItems = useMemo(() => {
        const rows = stageFilter ? baseItems.filter((i) => i.stage?.key === stageFilter) : baseItems;
        const direction = sortDir === "asc" ? 1 : -1;
        return [...rows].sort((a, b) => compareBy(sortKey, a, b) * direction);
    }, [baseItems, stageFilter, sortKey, sortDir]);

    const extraFilterCount = [stateFilter, ownerFilter, withFilter].filter(Boolean).length;
    const anyFilter = Boolean(extraFilterCount || query || stageFilter);

    const handleSort = (key) => {
        if (key === sortKey) {
            updateParams({ sort: key, dir: sortDir === "asc" ? "desc" : "asc" });
        } else {
            updateParams({ sort: key, dir: SORTS.find((s) => s.value === key)?.dir || "asc" });
        }
    };

    const clearFilters = () => {
        const next = new URLSearchParams();
        if (searchParams.get("sort")) next.set("sort", sortKey);
        if (searchParams.get("dir")) next.set("dir", sortDir);
        setSearchParams(next, { replace: true });
    };

    return (
        <div className="bg-white rounded-xl shadow-sm md:shadow-lg border border-gray-200">
            <div className="px-4 md:px-6 pt-4 pb-3 border-b border-gray-100 space-y-3">
                <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                        <h1 className="text-lg md:text-xl font-semibold text-gray-900">Work items</h1>
                        <p className="text-xs md:text-sm text-gray-500">
                            {loading ? "Loading…" : `${visibleItems.length} ${showingClosed ? "closed" : "open"} ${visibleItems.length === 1 ? "repair" : "repairs"}`}
                        </p>
                    </div>
                    <Link
                        to="/work-items/new"
                        className="shrink-0 px-3 py-2 rounded-lg text-sm font-medium bg-blue-600 text-white hover:bg-blue-700"
                    >
                        Create new
                    </Link>
                </div>

                <StageChips
                    stages={stageList}
                    counts={stageCounts}
                    openTotal={showingClosed ? null : baseItems.length}
                    selected={stageFilter}
                    onSelect={(key) => updateParams({ stage: key })}
                />
            </div>

            <div className="px-4 md:px-6 py-3 border-b border-gray-100 bg-gray-50 flex flex-col md:flex-row md:flex-wrap md:items-center gap-2 md:gap-3">
                <div className="flex items-center gap-2 md:flex-1 md:min-w-[14rem] md:max-w-sm">
                    <label className="relative flex-1 min-w-0">
                        <span className="sr-only">Search work items</span>
                        <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                            type="search"
                            value={query}
                            onChange={(e) => updateParams({ q: e.target.value })}
                            placeholder="RMA, customer or device"
                            className="w-full pl-9 pr-3 py-2 text-sm bg-white border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                        />
                    </label>

                    <button
                        type="button"
                        onClick={() => setFiltersOpen((v) => !v)}
                        aria-expanded={filtersOpen}
                        className="md:hidden shrink-0 inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium border bg-white border-gray-200 text-gray-700"
                    >
                        <SlidersHorizontal className="w-4 h-4" />
                        <span className="sr-only">Filters</span>
                        {extraFilterCount > 0 && (
                            <span className="min-w-[1.25rem] h-5 px-1 rounded-full bg-blue-600 text-white text-xs leading-5 text-center">
                                {extraFilterCount}
                            </span>
                        )}
                    </button>
                </div>

                <div className={`${filtersOpen ? "grid" : "hidden"} md:flex md:flex-wrap grid-cols-1 sm:grid-cols-2 md:items-center gap-2 md:gap-3`}>
                    <FilterSelect
                        label="State"
                        value={stateFilter}
                        onChange={(v) => updateParams({ state: v })}
                        options={STATE_FILTERS}
                    />
                    <FilterSelect
                        label="Owner"
                        value={ownerFilter}
                        onChange={(v) => updateParams({ owner: v })}
                        options={ownerOptions}
                    />
                    <FilterSelect
                        label="With"
                        value={withFilter}
                        onChange={(v) => updateParams({ with: v })}
                        options={withOptions}
                    />
                    <FilterSelect
                        label="Sort"
                        className="lg:hidden"
                        value={sortKey}
                        onChange={(v) => updateParams({ sort: v, dir: SORTS.find((s) => s.value === v)?.dir })}
                        options={SORTS}
                    />
                    {anyFilter && (
                        <button
                            type="button"
                            onClick={clearFilters}
                            className="justify-self-start inline-flex items-center gap-1 text-sm text-gray-600 hover:text-blue-700 py-2"
                        >
                            <X className="w-4 h-4" />
                            Clear filters
                        </button>
                    )}
                </div>
            </div>

            <div className="p-3 md:p-6">
                {error && (
                    <div className="mb-4 rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                        {error}
                    </div>
                )}

                {loading ? (
                    <p className="py-12 flex items-center justify-center gap-2 text-sm text-gray-500">
                        <Loader2 className="w-4 h-4 animate-spin" />
                        Loading work items…
                    </p>
                ) : visibleItems.length === 0 ? (
                    <EmptyState filtered={anyFilter} onClear={clearFilters} />
                ) : (
                    <>
                        <ul className="lg:hidden space-y-2">
                            {visibleItems.map((item) => (
                                <WorkItemCard key={item.id} item={item} />
                            ))}
                        </ul>
                        <WorkItemTable
                            items={visibleItems}
                            sortKey={sortKey}
                            sortDir={sortDir}
                            onSort={handleSort}
                            onOpen={(id) => navigate(`/work-items/${id}`)}
                        />
                    </>
                )}
            </div>
        </div>
    );
}

function StageChips({ stages, counts, openTotal, selected, onSelect }) {
    return (
        <div
            role="tablist"
            aria-label="Filter by stage"
            className="-mx-4 md:mx-0 px-4 md:px-0 flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
            <ChipButton active={!selected} onClick={() => onSelect("")}>
                All open
                {openTotal != null && <Count value={openTotal} active={!selected} />}
            </ChipButton>
            {stages.map((stage) => {
                const active = selected === stage.key;
                return (
                    <ChipButton key={stage.key} active={active} onClick={() => onSelect(stage.key)}>
                        <span className={`w-2 h-2 rounded-full ${stageDotClass(stage.key)}`} aria-hidden="true" />
                        {stage.name}
                        {!stage.is_terminal && <Count value={counts[stage.key] || 0} active={active} />}
                    </ChipButton>
                );
            })}
        </div>
    );
}

function ChipButton({ active, onClick, children }) {
    return (
        <button
            type="button"
            role="tab"
            aria-selected={active}
            onClick={onClick}
            className={`shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium border whitespace-nowrap transition-colors ${
                active
                    ? "bg-gray-900 text-white border-gray-900"
                    : "bg-white text-gray-700 border-gray-200 hover:border-gray-400"
            }`}
        >
            {children}
        </button>
    );
}

function Count({ value, active }) {
    return (
        <span className={`text-xs tabular-nums ${active ? "text-gray-300" : value ? "text-gray-500" : "text-gray-300"}`}>
            {value}
        </span>
    );
}

function FilterSelect({ label, value, onChange, options, className = "" }) {
    return (
        <label className={`flex items-center gap-2 ${className}`}>
            <span className="text-sm font-medium text-gray-600 w-12 md:w-auto shrink-0">{label}</span>
            <select
                value={value}
                onChange={(e) => onChange(e.target.value)}
                className="flex-1 md:flex-none min-w-0 md:min-w-[10rem] px-3 py-2 text-sm bg-white border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            >
                {options.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
            </select>
        </label>
    );
}

function StagePill({ stage }) {
    if (!stage) return <span className="text-gray-400">-</span>;
    return (
        <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-semibold ring-1 whitespace-nowrap ${stageChipClass(stage.key)}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${stageDotClass(stage.key)}`} aria-hidden="true" />
            {stage.name}
        </span>
    );
}

function StatePill({ item }) {
    if (item.state === "waiting" && item.pause) {
        return (
            <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold whitespace-nowrap ${STATE_STYLES.waiting}`}>
                <Pause className="w-3 h-3" aria-hidden="true" />
                Waiting on {item.pause.waiting_on}
            </span>
        );
    }
    return (
        <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-semibold whitespace-nowrap ${STATE_STYLES[item.state] ?? "bg-gray-100 text-gray-600"}`}>
            {STATE_LABELS[item.state] ?? item.state ?? "-"}
        </span>
    );
}

function Person({ person, compact = false }) {
    if (!person) return <span className="text-xs text-gray-400">Unassigned</span>;
    return (
        <span className="inline-flex items-center gap-2 min-w-0">
            <span
                className="w-6 h-6 shrink-0 rounded-full bg-gray-200 text-gray-700 text-[10px] font-bold flex items-center justify-center"
                aria-hidden="true"
            >
                {initials(person.name)}
            </span>
            <span className="min-w-0">
                <span className="block text-sm text-gray-800 truncate">{person.name}</span>
                {!compact && roleLabel(person.role) && (
                    <span className="block text-xs text-gray-500">{roleLabel(person.role)}</span>
                )}
            </span>
        </span>
    );
}

function DueDate({ item }) {
    if (!item.due_date) return <span className="text-gray-400">-</span>;
    const due = parseLocalDate(item.due_date);
    const today = startOfToday();
    const label = due.toLocaleDateString(undefined, { day: "numeric", month: "short" });
    if (item.state !== "done" && due < today) {
        return (
            <span className="inline-flex items-center gap-1 text-red-700 font-medium whitespace-nowrap">
                <AlertCircle className="w-3.5 h-3.5" aria-hidden="true" />
                {label}
                <span className="text-xs">overdue</span>
            </span>
        );
    }
    if (item.state !== "done" && due.getTime() === today.getTime()) {
        return <span className="text-amber-700 font-medium whitespace-nowrap">Today</span>;
    }
    return <span className="text-gray-700 whitespace-nowrap">{label}</span>;
}

function WorkItemCard({ item }) {
    const waiting = item.state === "waiting";
    return (
        <li>
            <Link
                to={`/work-items/${item.id}`}
                className={`block rounded-lg border p-3 active:bg-blue-50 hover:border-blue-300 ${
                    waiting ? "border-amber-200 bg-amber-50/40" : "border-gray-200"
                }`}
            >
                <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-blue-700">
                        {item.reference_id || `#${item.id}`}
                    </span>
                    <StagePill stage={item.stage} />
                </div>
                <p className="mt-1 text-sm font-medium text-gray-900 truncate">
                    {item.device_name || item.device_category_name || "No device"}
                </p>
                <p className="text-xs text-gray-500 truncate">
                    {[item.customer_name, item.device_name && item.device_category_name].filter(Boolean).join(" · ") || " "}
                </p>
                {waiting && item.pause?.reason && (
                    <p className="mt-1 text-xs text-amber-800 line-clamp-2">{item.pause.reason}</p>
                )}
                <div className="mt-2 flex items-center justify-between gap-2">
                    <StatePill item={item} />
                    <div className="flex items-center gap-3 min-w-0 text-xs">
                        {item.due_date && <DueDate item={item} />}
                        <Person person={item.responsible} compact />
                    </div>
                </div>
            </Link>
        </li>
    );
}

const TABLE_COLUMNS = [
    { key: "ref", label: "RMA #", sortable: true },
    { key: "device", label: "Device", sortable: true },
    { key: "customer", label: "Customer", sortable: true },
    { key: "stage", label: "Stage", sortable: true },
    { key: "state", label: "State" },
    { key: "with", label: "With" },
    { key: "due", label: "Due", sortable: true },
    { key: "created", label: "Created", sortable: true, className: "hidden xl:table-cell" },
];

function WorkItemTable({ items, sortKey, sortDir, onSort, onOpen }) {
    return (
        <div className="hidden lg:block">
            <table className="min-w-full text-sm">
                <thead>
                    <tr className="border-b border-gray-200">
                        {TABLE_COLUMNS.map((col) => {
                            const active = sortKey === col.key;
                            return (
                                <th
                                    key={col.key}
                                    scope="col"
                                    aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : undefined}
                                    className={`px-3 py-2 text-left text-xs font-semibold text-gray-500 uppercase tracking-wide ${col.className || ""}`}
                                >
                                    {col.sortable ? (
                                        <button
                                            type="button"
                                            onClick={() => onSort(col.key)}
                                            className={`inline-flex items-center gap-1 uppercase tracking-wide hover:text-gray-900 ${active ? "text-gray-900" : ""}`}
                                        >
                                            {col.label}
                                            {active && (sortDir === "asc"
                                                ? <ArrowUp className="w-3 h-3" />
                                                : <ArrowDown className="w-3 h-3" />)}
                                        </button>
                                    ) : col.label}
                                </th>
                            );
                        })}
                    </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                    {items.map((item) => (
                        <tr
                            key={item.id}
                            onClick={() => onOpen(item.id)}
                            className="cursor-pointer hover:bg-blue-50/50"
                        >
                            <td className="px-3 py-3 whitespace-nowrap">
                                <Link
                                    to={`/work-items/${item.id}`}
                                    onClick={(e) => e.stopPropagation()}
                                    className="font-semibold text-blue-700 hover:underline"
                                >
                                    {item.reference_id || `#${item.id}`}
                                </Link>
                            </td>
                            <td className="px-3 py-3 max-w-[16rem]">
                                <div className="text-gray-900 truncate">{item.device_name || "-"}</div>
                                {item.device_category_name && (
                                    <div className="text-xs text-gray-500 truncate">{item.device_category_name}</div>
                                )}
                            </td>
                            <td className="px-3 py-3 max-w-[12rem] text-gray-700 truncate">{item.customer_name || "-"}</td>
                            <td className="px-3 py-3"><StagePill stage={item.stage} /></td>
                            <td className="px-3 py-3 max-w-[14rem]">
                                <StatePill item={item} />
                                {item.state === "waiting" && item.pause?.reason && (
                                    <div className="mt-0.5 text-xs text-gray-500 truncate" title={item.pause.reason}>
                                        {item.pause.reason}
                                    </div>
                                )}
                            </td>
                            <td className="px-3 py-3 max-w-[12rem]"><Person person={item.responsible} /></td>
                            <td className="px-3 py-3"><DueDate item={item} /></td>
                            <td className="px-3 py-3 text-gray-500 whitespace-nowrap hidden xl:table-cell">
                                {formatCreated(item.created_date)}
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function EmptyState({ filtered, onClear }) {
    return (
        <div className="py-12 flex flex-col items-center text-center gap-2">
            <Inbox className="w-8 h-8 text-gray-300" aria-hidden="true" />
            <p className="text-sm text-gray-600">
                {filtered ? "No work items match these filters." : "No open work items."}
            </p>
            {filtered && (
                <button type="button" onClick={onClear} className="text-sm font-medium text-blue-700 hover:underline">
                    Clear filters
                </button>
            )}
        </div>
    );
}

function personOptions(items, field, employee, anyLabel) {
    const seen = new Map();
    let unassigned = false;
    items.forEach((item) => {
        const person = item[field];
        if (person) seen.set(person.id, person.name);
        else unassigned = true;
    });
    const others = [...seen.entries()]
        .filter(([id]) => id !== employee?.id)
        .map(([id, name]) => ({ value: String(id), label: name }))
        .sort((a, b) => a.label.localeCompare(b.label));
    return [
        { value: "", label: anyLabel },
        ...(employee ? [{ value: "me", label: "Me" }] : []),
        ...others,
        ...(unassigned ? [{ value: UNASSIGNED, label: "Unassigned" }] : []),
    ];
}

function matchesPerson(person, filter, employee) {
    if (!filter) return true;
    if (filter === "me") return person?.id === employee?.id;
    if (filter === UNASSIGNED) return !person;
    return String(person?.id) === filter;
}

function compareBy(key, a, b) {
    switch (key) {
        case "ref":
            return refNumber(a) - refNumber(b);
        case "stage":
            return (a.stage?.order ?? 0) - (b.stage?.order ?? 0) || refNumber(a) - refNumber(b);
        case "due": {
            const ad = a.due_date ? parseLocalDate(a.due_date).getTime() : Infinity;
            const bd = b.due_date ? parseLocalDate(b.due_date).getTime() : Infinity;
            return ad === bd ? 0 : ad < bd ? -1 : 1;
        }
        case "device":
            return (a.device_name || "").localeCompare(b.device_name || "");
        case "customer":
            return (a.customer_name || "").localeCompare(b.customer_name || "");
        case "created":
        default:
            return new Date(a.created_date) - new Date(b.created_date);
    }
}

function refNumber(item) {
    const match = /(\d+)\s*$/.exec(item.reference_id || "");
    return match ? Number(match[1]) : item.id;
}

// `new Date("2026-12-05")` parses as UTC midnight, which lands on the 4th in
// negative offsets — build the date in local time instead.
function parseLocalDate(value) {
    const [y, m, d] = String(value).slice(0, 10).split("-").map(Number);
    return new Date(y, m - 1, d);
}

function startOfToday() {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function formatCreated(value) {
    if (!value) return "-";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function roleLabel(role) {
    if (!role || role === "any") return null;
    return ROLE_LABELS[role] ?? role;
}

function initials(name = "") {
    return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("") || "?";
}
