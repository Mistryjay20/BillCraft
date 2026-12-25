import { cn } from '../../utils/cn.js';

export function Card({ children, className, ...props }) {
  return (
    <div
      className={cn('bg-white border border-slate-200 rounded-xl', className)}
      {...props}
    >
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, action, className }) {
  return (
    <div className={cn('flex items-center justify-between gap-4 px-5 py-4 border-b border-slate-100', className)}>
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-[#111827] truncate">{title}</h3>
        {subtitle && <p className="text-xs text-[#64748B] mt-0.5 truncate">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
