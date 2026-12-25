import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';
import { cn } from '../../utils/cn.js';

export function SearchableSelect({
  value,
  onChange,
  options = [],
  placeholder = 'Select...',
  searchPlaceholder = 'Search...',
  emptyMessage = 'No matching records found',
  disabled = false,
  searchable = true,
  className = '',
  compact = false,
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const containerRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    const onDocMouseDown = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocMouseDown);
    return () => document.removeEventListener('mousedown', onDocMouseDown);
  }, []);

  useEffect(() => {
    if (open && searchable) {
      setTimeout(() => inputRef.current?.focus(), 20);
    } else if (!open) {
      setQuery('');
    }
  }, [open, searchable]);

  const normalizedOptions = options.map((opt) =>
    typeof opt === 'string'
      ? { value: opt, label: opt, sublabel: '' }
      : opt
  );

  const selected = normalizedOptions.find((o) => String(o.value) === String(value));
  const filtered = normalizedOptions.filter((o) => {
    if (!query.trim()) return true;
    const q = query.trim().toLowerCase();
    return (
      String(o.label || '').toLowerCase().includes(q) ||
      String(o.sublabel || '').toLowerCase().includes(q) ||
      String(o.badge || '').toLowerCase().includes(q)
    );
  });

  return (
    <div ref={containerRef} className={cn('relative', className)}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          'w-full flex items-center justify-between gap-2 bg-white border border-slate-200 rounded-lg text-left transition-colors cursor-pointer',
          'hover:border-slate-300 focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 focus:border-[#2563EB]',
          'disabled:bg-slate-50 disabled:text-slate-400 disabled:cursor-not-allowed',
          compact ? 'h-8 px-2.5 text-xs' : 'h-9 px-3 text-sm'
        )}
      >
        <span className={cn('truncate', selected || value ? 'text-[#111827] font-medium' : 'text-slate-400')}>
          {selected ? selected.label : value ? String(value) : placeholder}
        </span>
        <div className="flex items-center gap-1 shrink-0">
          {value && !disabled && (
            <span
              role="button"
              tabIndex={-1}
              onClick={(e) => {
                e.stopPropagation();
                onChange('', null);
              }}
              className="p-0.5 text-slate-400 hover:text-slate-700 rounded"
              title="Clear selection"
            >
              <X className="w-3 h-3" />
            </span>
          )}
          <ChevronDown className={cn('w-3.5 h-3.5 text-slate-400 transition-transform', open && 'rotate-180')} />
        </div>
      </button>

      {open && (
        <div className="absolute z-40 mt-1 w-full min-w-[220px] bg-white border border-slate-200 rounded-xl shadow-lg overflow-hidden">
          {searchable && (
            <div className="p-2 border-b border-slate-100 bg-slate-50/60">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  ref={inputRef}
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') setOpen(false);
                    if (e.key === 'Enter' && filtered.length > 0) {
                      e.preventDefault();
                      onChange(filtered[0].value, filtered[0]);
                      setOpen(false);
                    }
                  }}
                  placeholder={searchPlaceholder}
                  className="w-full h-7 pl-7 pr-2 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:border-[#2563EB]"
                />
              </div>
            </div>
          )}

          <div className="max-h-56 overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-center text-xs text-[#64748B]">{emptyMessage}</div>
            ) : (
              filtered.map((opt) => {
                const isSelected = String(opt.value) === String(value);
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => {
                      onChange(opt.value, opt);
                      setOpen(false);
                    }}
                    className={cn(
                      'w-full px-3 py-2 text-left flex items-center justify-between gap-2 text-xs hover:bg-slate-50 cursor-pointer',
                      isSelected && 'bg-[#EFF6FF] text-[#2563EB]'
                    )}
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-[#111827] truncate">{opt.label}</div>
                      {opt.sublabel && (
                        <div className="text-[11px] text-[#64748B] truncate">{opt.sublabel}</div>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {opt.badge && (
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-[#475569]">
                          {opt.badge}
                        </span>
                      )}
                      {isSelected && <Check className="w-3.5 h-3.5 text-[#2563EB]" />}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
