import { STATUS_META } from '../../utils/formatters.js';
import { cn } from '../../utils/cn.js';

export function StatusLabel({ status, className }) {
  const meta = STATUS_META[status] || { color: 'text-[#64748B]', dot: 'bg-slate-400', label: status };
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap', meta.color, className)}>
      <span className={cn('w-1.5 h-1.5 rounded-full shrink-0', meta.dot)} aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}
