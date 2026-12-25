import { useMemo, useState } from 'react';
import {
  useTable,
  tableFeatures,
  rowSortingFeature,
  rowPaginationFeature,
  createCoreRowModel,
  createSortedRowModel,
  createPaginatedRowModel,
  sortFns,
  flexRender,
} from '@tanstack/react-table';
import { ArrowUpDown, ChevronLeft, ChevronRight } from 'lucide-react';
import { cn } from '../../utils/cn.js';

export function DataTable({
  columns,
  data = [],
  pageSize = 10,
  emptyTitle = 'No records found',
  emptyDescription = 'Try adjusting your search or filters.',
  emptyAction = null,
  isLoading = false,
}) {
  const [sorting, setSorting] = useState([]);

  const features = useMemo(
    () =>
      tableFeatures({
        rowSortingFeature,
        rowPaginationFeature,
        coreRowModel: createCoreRowModel(),
        sortedRowModel: createSortedRowModel(),
        paginatedRowModel: createPaginatedRowModel(),
        sortFns,
      }),
    []
  );

  const table = useTable(
    {
      features,
      data,
      columns,
      state: { sorting },
      onSortingChange: setSorting,
      initialState: { pagination: { pageSize, pageIndex: 0 } },
    },
    (state) => ({ sorting: state.sorting, pagination: state.pagination })
  );

  if (isLoading) {
    return (
      <div className="divide-y divide-slate-100">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="h-11 px-4 flex items-center gap-4 animate-pulse">
            <div className="h-3.5 w-28 bg-slate-100 rounded" />
            <div className="h-3.5 w-40 bg-slate-100 rounded" />
            <div className="h-3.5 w-20 bg-slate-100 rounded ml-auto" />
          </div>
        ))}
      </div>
    );
  }

  if (!data.length) {
    return (
      <div className="py-12 px-6 text-center">
        <p className="text-sm font-medium text-[#111827]">{emptyTitle}</p>
        <p className="text-xs text-[#64748B] mt-1 max-w-sm mx-auto">{emptyDescription}</p>
        {emptyAction && <div className="mt-4">{emptyAction}</div>}
      </div>
    );
  }

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-slate-200 bg-slate-50/70">
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort();
                  const alignRight = header.column.columnDef.meta?.align === 'right';
                  return (
                    <th
                      key={header.id}
                      className={cn(
                        'h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap select-none',
                        alignRight && 'text-right'
                      )}
                    >
                      {header.isPlaceholder ? null : canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className={cn(
                            'inline-flex items-center gap-1 hover:text-[#111827] cursor-pointer',
                            alignRight && 'flex-row-reverse'
                          )}
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          <ArrowUpDown className="w-3 h-3 text-slate-400" />
                        </button>
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-slate-100">
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="hover:bg-slate-50/80 transition-colors">
                {row.getAllCells().map((cell) => {
                  const alignRight = cell.column.columnDef.meta?.align === 'right';
                  return (
                    <td
                      key={cell.id}
                      className={cn(
                        'h-11 px-4 text-sm text-[#111827] align-middle',
                        alignRight && 'text-right tabular-nums'
                      )}
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {table.getPageCount() > 1 && (
        <div className="flex items-center justify-between px-4 py-3 border-t border-slate-100 text-xs text-[#64748B]">
          <span className="tabular-nums">
            Page {(table.state?.pagination?.pageIndex ?? 0) + 1} of {table.getPageCount()} · {data.length} records
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => table.previousPage()}
              disabled={!table.getCanPreviousPage()}
              className="h-7 px-2.5 border border-slate-200 rounded-md hover:bg-slate-50 disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Prev
            </button>
            <button
              type="button"
              onClick={() => table.nextPage()}
              disabled={!table.getCanNextPage()}
              className="h-7 px-2.5 border border-slate-200 rounded-md hover:bg-slate-50 disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
            >
              Next
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
