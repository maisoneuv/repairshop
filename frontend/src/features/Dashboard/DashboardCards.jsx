import { Link } from "react-router-dom";

/* ─── helper: relative time ─── */
export function timeAgo(isoString) {
  const seconds = Math.floor((Date.now() - new Date(isoString).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function formatDate(val) {
  if (!val) return "—";
  return new Date(val).toLocaleDateString();
}

/* ─── small presentational helpers ─── */

export function KpiCard({ label, value, accent = "blue", icon }) {
  const textColor = {
    blue: "text-blue-600",
    rose: "text-rose-600",
    amber: "text-amber-600",
    emerald: "text-emerald-600",
  };
  return (
    <div className="bg-white rounded-xl shadow-lg border border-gray-200 p-4 md:p-5">
      <div className="flex items-center justify-between">
        <p className="text-xs md:text-sm font-medium text-gray-500 uppercase tracking-wider">
          {label}
        </p>
        {icon && (
          <span className={`text-lg ${textColor[accent]}`}>{icon}</span>
        )}
      </div>
      <p className={`text-2xl md:text-3xl font-bold mt-1 ${textColor[accent]}`}>
        {value}
      </p>
    </div>
  );
}

export function SectionCard({ title, children, className = "" }) {
  return (
    <div className={`bg-white rounded-xl shadow-lg border border-gray-200 ${className}`}>
      <div className="px-4 md:px-6 py-3 md:py-4 border-b border-gray-100">
        <h2 className="text-sm font-semibold text-gray-800 uppercase tracking-wider">
          {title}
        </h2>
      </div>
      <div className="p-4 md:p-6">{children}</div>
    </div>
  );
}

export function EmptyState({ message }) {
  return (
    <p className="py-6 text-center text-sm text-gray-400">{message}</p>
  );
}

/* ─── Dashboard Sections ─── */

export function RecentNotesCard({ notes }) {
  if (!notes || notes.length === 0) {
    return (
      <SectionCard title="Recent Notes">
        <EmptyState message="No recent notes" />
      </SectionCard>
    );
  }
  return (
    <SectionCard title="Recent Notes">
      <ul className="space-y-3 max-h-64 overflow-y-auto">
        {notes.map((note) => (
          <li key={note.id} className="py-2 px-3 rounded-lg hover:bg-gray-50 transition-colors">
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-2 min-w-0">
                {note.author_name && (
                  <span className="text-xs font-medium text-gray-700">
                    {note.author_name}
                  </span>
                )}
                {note.work_item_reference_id && (
                  <Link
                    to={`/work-items/${note.work_item_id}`}
                    className="text-xs text-blue-600 hover:underline flex-shrink-0"
                  >
                    {note.work_item_reference_id}
                  </Link>
                )}
              </div>
              <span className="text-xs text-gray-400 flex-shrink-0 ml-2">
                {timeAgo(note.created_at)}
              </span>
            </div>
            <p className="text-sm text-gray-600 line-clamp-2">{note.content}</p>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}

export function FinancialSummaryCard({ data }) {
  return (
    <SectionCard title="Financial Summary">
      <div className="grid grid-cols-3 gap-3 mb-4">
        {[
          { label: "Today", value: data.revenue_today },
          { label: "This Week", value: data.revenue_week },
          { label: "This Month", value: data.revenue_month },
        ].map((r) => (
          <div key={r.label} className="text-center p-3 rounded-lg bg-gray-50 border border-gray-100">
            <p className="text-xs text-gray-500 uppercase tracking-wider">{r.label}</p>
            <p className="text-lg font-bold text-gray-800 mt-1">
              {parseFloat(r.value).toLocaleString("pl-PL", { minimumFractionDigits: 2 })} PLN
            </p>
          </div>
        ))}
      </div>

      {data.register_balances.length > 0 ? (
        <>
          <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
            Cash Registers
          </h3>
          <ul className="space-y-1.5">
            {data.register_balances.map((reg) => (
              <li key={reg.id} className="flex items-center justify-between py-1.5 px-3 rounded-lg bg-gray-50">
                <div>
                  <span className="text-sm font-medium text-gray-700">{reg.name}</span>
                  <span className="text-xs text-gray-400 ml-2">{reg.shop_name}</span>
                </div>
                <span className="text-sm font-semibold text-gray-800">
                  {parseFloat(reg.current_balance).toLocaleString("pl-PL", { minimumFractionDigits: 2 })} PLN
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <EmptyState message="No active cash registers" />
      )}
    </SectionCard>
  );
}

/* ─── Loading skeleton ─── */
export function DashboardSkeleton() {
  return (
    <div className="space-y-6 animate-pulse">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="bg-gray-200 rounded-xl h-24" />
        ))}
      </div>
      <div className="bg-gray-200 rounded-xl h-20" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-gray-200 rounded-xl h-64" />
        <div className="bg-gray-200 rounded-xl h-64" />
      </div>
      <div className="bg-gray-200 rounded-xl h-48" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-gray-200 rounded-xl h-48" />
        <div className="bg-gray-200 rounded-xl h-48" />
      </div>
    </div>
  );
}
