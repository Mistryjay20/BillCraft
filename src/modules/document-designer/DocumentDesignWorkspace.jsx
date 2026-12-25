import { useEffect, useRef, useState } from 'react';
import { Stage, Layer, Rect, Text, Line, Group, Transformer, Image as KonvaImage } from 'react-konva';
import { Plus, Search, Trash2, Copy, AlignLeft, AlignCenter, AlignRight } from 'lucide-react';
import { useBuilderStore } from '../../stores/useBuilderStore.js';
import { DOCUMENT_TOOLKIT_CATEGORIES, createDocumentElementFromToolkit } from './documentToolkit.js';
import { DocumentPropertiesInspector } from './DocumentPropertiesInspector.jsx';
import { getPaperDimensions, mmToPx, pxToMm } from '../../../shared/paperSizes.js';
import { Input } from '../../components/ui/Input.jsx';
import { cn } from '../../utils/cn.js';

function useLoadedImage(src) {
  const [img, setImg] = useState(null);
  useEffect(() => {
    if (!src || String(src).includes('{{')) {
      setImg(null);
      return;
    }
    let active = true;
    const image = new window.Image();
    image.crossOrigin = 'anonymous';
    image.onload = () => {
      if (active) setImg(image);
    };
    image.onerror = () => {
      if (active) setImg(null);
    };
    image.src = src;
    return () => {
      active = false;
    };
  }, [src]);
  return img;
}

function CanvasElementNode({
  el,
  zoom,
  snapToGrid,
  gridSizeMm,
  paper,
  pageElements,
  templateFont,
  readOnly,
  onSelect,
  onChange,
  onGuides,
}) {
  const shapeRef = useRef(null);

  const marginMm = Math.max(0, Number(el.style?.margin || 0));
  const xPx = mmToPx(Number(el.x || 0) + marginMm, zoom);
  const yPx = mmToPx(Number(el.y || 0) + marginMm, zoom);
  const wPx = Math.max(6, mmToPx(Math.max(2, Number(el.width || 40) - marginMm * 2), zoom));
  const hPx = Math.max(4, mmToPx(Math.max(1, Number(el.height || 8) - marginMm * 2), zoom));
  const style = el.style || {};
  const fontFamily = style.fontFamily || templateFont || 'Plus Jakarta Sans';

  const imgCandidate =
    el.type === 'image' || el.type === 'company_logo'
      ? style.src || (el.content && !String(el.content).includes('{{') ? el.content : '/src/assets/images/shree_enterprises_logo_1794545384963.jpg')
      : '';
  const loadedImg = useLoadedImage(imgCandidate);

  const snapValue = (mm) => {
    if (!snapToGrid) return Math.round(mm * 10) / 10;
    return Math.round((Math.round(mm / gridSizeMm) * gridSizeMm) * 10) / 10;
  };

  const handleDragMove = (e) => {
    const node = e.target;
    let mmX = pxToMm(node.x(), zoom) - marginMm;
    let mmY = pxToMm(node.y(), zoom) - marginMm;

    const guides = [];
    const pageCenterX = paper.widthMm / 2;
    const pageCenterY = paper.heightMm / 2;
    const elW = Number(el.width || 0);
    const elH = Number(el.height || 0);

    if (Math.abs(mmX + elW / 2 - pageCenterX) < 1.8) {
      mmX = pageCenterX - elW / 2;
      guides.push({ type: 'v', posMm: pageCenterX });
    }
    if (Math.abs(mmY + elH / 2 - pageCenterY) < 1.8) {
      mmY = pageCenterY - elH / 2;
      guides.push({ type: 'h', posMm: pageCenterY });
    }

    for (const sib of pageElements) {
      if (sib.id === el.id) continue;
      const sx = Number(sib.x || 0);
      const sy = Number(sib.y || 0);
      const sw = Number(sib.width || 0);
      const sh = Number(sib.height || 0);

      if (Math.abs(mmX - sx) < 1.5) {
        mmX = sx;
        guides.push({ type: 'v', posMm: sx });
      } else if (Math.abs(mmX + elW - (sx + sw)) < 1.5) {
        mmX = sx + sw - elW;
        guides.push({ type: 'v', posMm: sx + sw });
      } else if (Math.abs(mmX + elW / 2 - (sx + sw / 2)) < 1.5) {
        mmX = sx + sw / 2 - elW / 2;
        guides.push({ type: 'v', posMm: sx + sw / 2 });
      }

      if (Math.abs(mmY - sy) < 1.5) {
        mmY = sy;
        guides.push({ type: 'h', posMm: sy });
      } else if (Math.abs(mmY + elH - (sy + sh)) < 1.5) {
        mmY = sy + sh - elH;
        guides.push({ type: 'h', posMm: sy + sh });
      } else if (Math.abs(mmY + elH / 2 - (sy + sh / 2)) < 1.5) {
        mmY = sy + sh / 2 - elH / 2;
        guides.push({ type: 'h', posMm: sy + sh / 2 });
      }
    }

    node.x(mmToPx(mmX + marginMm, zoom));
    node.y(mmToPx(mmY + marginMm, zoom));
    onGuides(guides.slice(0, 4));
  };

  const handleDragEnd = (e) => {
    onGuides([]);
    const node = e.target;
    const rawX = Math.max(0, pxToMm(node.x(), zoom) - marginMm);
    const rawY = Math.max(0, pxToMm(node.y(), zoom) - marginMm);
    onChange(el.id, { x: snapValue(rawX), y: snapValue(rawY) });
  };

  const handleTransformEnd = () => {
    const node = shapeRef.current;
    if (!node) return;
    const scaleX = node.scaleX();
    const scaleY = node.scaleY();
    node.scaleX(1);
    node.scaleY(1);
    const nextX = Math.max(0, pxToMm(node.x(), zoom) - marginMm);
    const nextY = Math.max(0, pxToMm(node.y(), zoom) - marginMm);
    const nextW = Math.max(4, pxToMm(wPx * scaleX, zoom) + marginMm * 2);
    const nextH = Math.max(1, pxToMm(hPx * scaleY, zoom) + marginMm * 2);
    onChange(el.id, {
      x: snapValue(nextX),
      y: snapValue(nextY),
      width: snapToGrid ? Math.max(4, snapValue(nextW)) : Math.round(nextW * 10) / 10,
      height: el.type === 'divider' || el.type === 'line' ? 1 : snapToGrid ? Math.max(2, snapValue(nextH)) : Math.round(nextH * 10) / 10,
    });
  };

  const isTable = el.type === 'product_table' || el.type === 'repeating_table';
  const isDivider = el.type === 'divider' || el.type === 'line';
  const isBox = el.type === 'rectangle' || el.type === 'border';
  const isImage = el.type === 'company_logo' || el.type === 'image';
  const isCode = el.type === 'qr_code' || el.type === 'barcode';
  const isSignature = el.type === 'signature';

  const bgFill =
    style.backgroundColor && style.backgroundColor !== 'transparent'
      ? style.backgroundColor
      : 'rgba(255,255,255,0.01)';

  return (
    <Group
      ref={shapeRef}
      id={el.id}
      x={xPx}
      y={yPx}
      width={wPx}
      height={hPx}
      draggable={!readOnly && !el.locked}
      onClick={(e) => {
        e.cancelBubble = true;
        onSelect(el.id, e.evt.shiftKey || e.evt.ctrlKey || e.evt.metaKey);
      }}
      onTap={(e) => {
        e.cancelBubble = true;
        onSelect(el.id, false);
      }}
      onDragMove={handleDragMove}
      onDragEnd={handleDragEnd}
      onTransformEnd={handleTransformEnd}
    >
      {isDivider ? (
        <>
          <Rect width={wPx} height={Math.max(8, hPx)} fill="transparent" />
          <Line
            points={[0, 2, wPx, 2]}
            stroke={style.strokeColor || '#CBD5E1'}
            strokeWidth={Math.max(1, (style.strokeWidth || 1) * zoom)}
            dash={style.strokeStyle === 'dashed' ? [6 * zoom, 4 * zoom] : undefined}
          />
        </>
      ) : isBox ? (
        <Rect
          width={wPx}
          height={hPx}
          fill={bgFill}
          stroke={style.borderColor || '#94A3B8'}
          strokeWidth={Math.max(1, (style.borderWidth || 1) * zoom)}
          cornerRadius={mmToPx(style.borderRadius || 0, zoom)}
        />
      ) : isTable ? (
        <>
          <Rect width={wPx} height={hPx} fill="#FFFFFF" stroke={style.borderColor || '#CBD5E1'} strokeWidth={1} />
          <Rect width={wPx} height={Math.min(hPx, 22 * zoom)} fill={style.headerBg || '#111827'} />
          <Text
            text={
              el.type === 'repeating_table'
                ? 'Repeating Section Columns · {{repeating_rows}}'
                : `#   Item${style.showHsn !== false ? ' (HSN)' : ''}     Qty     Rate${style.showDiscount ? '   Disc%' : ''}${style.showTax !== false ? '   GST%' : ''}    Total`
            }
            x={6 * zoom}
            y={5 * zoom}
            width={Math.max(10, wPx - 12 * zoom)}
            fontFamily={fontFamily}
            fontSize={Math.max(7.5, Number(style.fontSize || 8.5) * zoom * 1.05)}
            fontStyle="bold"
            fill={style.headerColor || '#FFFFFF'}
          />
          <Text
            text={
              el.type === 'repeating_table'
                ? 'Row 1 · Bound from Form Repeating Section\nRow 2 · Auto-populated on Invoice PDF'
                : '1   Office Chair     2   4,500.00   18%   10,620.00\n2   Keyboard         1   1,000.00   18%    1,180.00'
            }
            x={6 * zoom}
            y={28 * zoom}
            width={Math.max(10, wPx - 12 * zoom)}
            fontFamily={fontFamily}
            fontSize={Math.max(7.5, Number(style.fontSize || 8.5) * zoom)}
            lineHeight={1.6}
            fill="#334155"
          />
        </>
      ) : isImage ? (
        <>
          <Rect
            width={wPx}
            height={hPx}
            fill={style.backgroundColor && style.backgroundColor !== 'transparent' ? style.backgroundColor : '#F8FAFC'}
            stroke={style.borderWidth ? style.borderColor || '#94A3B8' : '#94A3B8'}
            dash={style.borderWidth ? undefined : [4, 3]}
            strokeWidth={style.borderWidth ? Math.max(1, style.borderWidth * zoom) : 1}
            cornerRadius={mmToPx(style.borderRadius || 1, zoom)}
          />
          {loadedImg ? (
            <KonvaImage
              image={loadedImg}
              x={mmToPx(style.padding || 0, zoom)}
              y={mmToPx(style.padding || 0, zoom)}
              width={Math.max(4, wPx - mmToPx((style.padding || 0) * 2, zoom))}
              height={Math.max(4, hPx - mmToPx((style.padding || 0) * 2, zoom))}
            />
          ) : (
            <Text
              text={el.label || 'IMAGE'}
              width={wPx}
              height={hPx}
              align="center"
              verticalAlign="middle"
              fontFamily={fontFamily}
              fontSize={Math.max(8, 9 * zoom)}
              fill="#475569"
            />
          )}
        </>
      ) : isCode ? (
        <>
          <Rect
            width={wPx}
            height={hPx}
            fill={style.backgroundColor && style.backgroundColor !== 'transparent' ? style.backgroundColor : '#F8FAFC'}
            stroke={style.borderWidth ? style.borderColor || '#94A3B8' : '#94A3B8'}
            dash={style.borderWidth ? undefined : [4, 3]}
            strokeWidth={style.borderWidth ? Math.max(1, style.borderWidth * zoom) : 1}
            cornerRadius={mmToPx(style.borderRadius || 1, zoom)}
          />
          <Text
            text={el.type === 'qr_code' ? 'QR CODE\n{{qr_payload}}' : '||| BARCODE |||'}
            width={wPx}
            height={hPx}
            align="center"
            verticalAlign="middle"
            fontFamily="JetBrains Mono"
            fontSize={Math.max(7.5, 8.5 * zoom)}
            fill="#475569"
          />
        </>
      ) : isSignature ? (
        <>
          <Rect
            width={wPx}
            height={hPx}
            fill="rgba(255,255,255,0.01)"
            stroke="#E2E8F0"
            dash={[3, 3]}
            strokeWidth={0.75}
          />
          <Line
            points={[4 * zoom, Math.max(8, hPx * 0.56), Math.max(8, wPx - 4 * zoom), Math.max(8, hPx * 0.56)]}
            stroke="#94A3B8"
            strokeWidth={1}
          />
          <Text
            text={el.content || 'Authorized Signatory'}
            x={2 * zoom}
            y={Math.max(10, hPx * 0.6)}
            width={Math.max(8, wPx - 4 * zoom)}
            height={Math.max(8, hPx * 0.38)}
            fontFamily={fontFamily}
            fontSize={Math.max(7.5, Number(style.fontSize || 8.5) * zoom * 1.15)}
            fontStyle={Number(style.fontWeight || 600) >= 600 ? 'bold' : 'normal'}
            fill={style.color || '#111827'}
            align={style.align || 'center'}
            lineHeight={1.2}
          />
        </>
      ) : (
        <>
          <Rect
            width={wPx}
            height={hPx}
            fill={bgFill}
            stroke={style.borderWidth ? style.borderColor || '#CBD5E1' : '#E2E8F0'}
            strokeWidth={style.borderWidth ? Math.max(1, Number(style.borderWidth) * zoom * 0.75) : 0.5}
            dash={style.borderWidth ? undefined : [3, 3]}
            cornerRadius={mmToPx(style.borderRadius || 0, zoom)}
          />
          <Text
            text={el.content || el.label || ''}
            x={mmToPx(style.padding ?? 0.8, zoom)}
            y={mmToPx(style.padding ?? 0.6, zoom)}
            width={Math.max(10, wPx - mmToPx((style.padding ?? 0.8) * 2, zoom))}
            height={Math.max(8, hPx - mmToPx((style.padding ?? 0.6) * 2, zoom))}
            fontFamily={fontFamily}
            fontSize={Math.max(8, Number(style.fontSize || 9.5) * zoom * 1.2)}
            fontStyle={Number(style.fontWeight || 400) >= 600 ? 'bold' : 'normal'}
            fill={style.color || '#111827'}
            align={style.align || 'left'}
            lineHeight={1.35}
          />
        </>
      )}
    </Group>
  );
}

export function DocumentDesignWorkspace({ readOnly = false }) {
  const {
    paperConfig,
    documentElements,
    styling,
    activePage,
    zoom,
    showGrid,
    snapToGrid,
    gridSizeMm,
    selectedElementIds,
    setActivePage,
    selectElements,
    addDocumentElement,
    updateDocumentElement,
    deleteSelectedElements,
    duplicateSelectedElements,
    alignSelectedElements,
    copySelection,
    pasteSelection,
    nudgeSelectedElements,
    undo,
    redo,
    addPage,
    deletePage,
  } = useBuilderStore();

  const [toolkitSearch, setToolkitSearch] = useState('');
  const [guides, setGuides] = useState([]);
  const stageRef = useRef(null);
  const trRef = useRef(null);

  const paper = getPaperDimensions(paperConfig);
  const stageWidthPx = mmToPx(paper.widthMm, zoom);
  const stageHeightPx = mmToPx(paper.heightMm, zoom);

  const pages = Array.from(new Set([1, activePage, ...documentElements.map((e) => Number(e.page || 1))])).sort((a, b) => a - b);
  const pageElements = documentElements.filter((e) => Number(e.page || 1) === activePage && e.visible !== false);

  useEffect(() => {
    const tr = trRef.current;
    const stage = stageRef.current;
    if (!tr || !stage) return;
    if (readOnly) {
      tr.nodes([]);
      tr.getLayer()?.batchDraw();
      return;
    }
    const nodes = selectedElementIds
      .map((id) => stage.findOne(`#${id}`))
      .filter(Boolean);
    tr.nodes(nodes);
    tr.getLayer()?.batchDraw();
  }, [selectedElementIds, pageElements, zoom, readOnly]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (readOnly) return;
      const tag = document.activeElement?.tagName?.toLowerCase();
      if (['input', 'textarea', 'select'].includes(tag)) return;

      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        deleteSelectedElements();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        selectElements(pageElements.filter((el) => !el.locked).map((el) => el.id));
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        redo();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'c') {
        e.preventDefault();
        copySelection();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'v') {
        e.preventDefault();
        pasteSelection();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        duplicateSelectedElements();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        nudgeSelectedElements(e.shiftKey ? -5 : -1, 0);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        nudgeSelectedElements(e.shiftKey ? 5 : 1, 0);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        nudgeSelectedElements(0, e.shiftKey ? -5 : -1);
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        nudgeSelectedElements(0, e.shiftKey ? 5 : 1);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    readOnly,
    pageElements,
    selectElements,
    deleteSelectedElements,
    undo,
    redo,
    copySelection,
    pasteSelection,
    duplicateSelectedElements,
    nudgeSelectedElements,
  ]);

  const handleSelect = (id, multi) => {
    if (multi) {
      const exists = selectedElementIds.includes(id);
      selectElements(exists ? selectedElementIds.filter((x) => x !== id) : [...selectedElementIds, id]);
    } else {
      selectElements([id]);
    }
  };

  const handleCanvasDrop = (e) => {
    if (readOnly) return;
    e.preventDefault();
    const raw = e.dataTransfer.getData('application/billcraft-doc-el');
    if (!raw) return;
    try {
      const item = JSON.parse(raw);
      const rect = e.currentTarget.getBoundingClientRect();
      const rawX = Math.max(2, pxToMm(e.clientX - rect.left, zoom) - item.width / 2);
      const rawY = Math.max(2, pxToMm(e.clientY - rect.top, zoom) - item.height / 2);
      const xMm = snapToGrid ? Math.round(rawX / gridSizeMm) * gridSizeMm : rawX;
      const yMm = snapToGrid ? Math.round(rawY / gridSizeMm) * gridSizeMm : rawY;
      addDocumentElement(createDocumentElementFromToolkit(item, xMm, yMm, activePage));
    } catch {
      // ignore invalid drop
    }
  };

  const filteredCats = DOCUMENT_TOOLKIT_CATEGORIES.map((cat) => ({
    ...cat,
    items: cat.items.filter((i) => i.label.toLowerCase().includes(toolkitSearch.toLowerCase())),
  })).filter((c) => c.items.length > 0);

  const gridLines = [];
  if (showGrid) {
    for (let x = gridSizeMm; x < paper.widthMm; x += gridSizeMm) {
      gridLines.push({ key: `vx-${x}`, points: [mmToPx(x, zoom), 0, mmToPx(x, zoom), stageHeightPx] });
    }
    for (let y = gridSizeMm; y < paper.heightMm; y += gridSizeMm) {
      gridLines.push({ key: `hy-${y}`, points: [0, mmToPx(y, zoom), stageWidthPx, mmToPx(y, zoom)] });
    }
  }

  return (
    <div className="flex-1 grid grid-cols-12 min-h-0 overflow-hidden bg-[#F1F5F9]">
      {/* LEFT PANEL: Document Elements Toolkit */}
      <div className="col-span-3 border-r border-slate-200 bg-white flex flex-col min-h-0">
        <div className="p-3 border-b border-slate-100">
          <div className="text-xs font-semibold text-[#111827] mb-2">Document Elements</div>
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <Input
              value={toolkitSearch}
              onChange={(e) => setToolkitSearch(e.target.value)}
              placeholder="Search elements..."
              className="h-8 pl-8 text-xs"
            />
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-3 space-y-4">
          {filteredCats.map((cat) => (
            <div key={cat.id} className="space-y-1.5">
              <div className="text-[11px] font-semibold text-[#64748B] px-1">{cat.title}</div>
              <div className="space-y-1">
                {cat.items.map((item) => (
                  <div
                    key={item.type}
                    draggable={!readOnly}
                    onDragStart={(e) => {
                      if (readOnly) return;
                      e.dataTransfer.setData('application/billcraft-doc-el', JSON.stringify({ ...item, category: cat.id }));
                    }}
                    className={cn(
                      'flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-xs',
                      readOnly
                        ? 'opacity-70 cursor-default'
                        : 'hover:border-[#2563EB]/50 hover:bg-[#EFF6FF]/40 cursor-grab active:cursor-grabbing'
                    )}
                  >
                    <span className="font-medium text-[#111827] truncate">{item.label}</span>
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => addDocumentElement(createDocumentElementFromToolkit({ ...item, category: cat.id }, 15, 25, activePage))}
                        className="p-1 text-slate-400 hover:text-[#2563EB] cursor-pointer"
                        title={`Add ${item.label}`}
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* CENTER PANEL: Konva Interactive Document Canvas */}
      <div className="col-span-6 flex flex-col min-h-0 overflow-hidden">
        {/* Page Management, Alignment & Coordinate Info Bar */}
        <div className="px-4 py-2 bg-white border-b border-slate-200 flex items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-1.5 overflow-x-auto">
            {pages.map((p) => (
              <div key={p} className="inline-flex items-center shrink-0">
                <button
                  type="button"
                  onClick={() => setActivePage(p)}
                  className={cn(
                    'px-2.5 py-1 rounded-md font-medium cursor-pointer',
                    activePage === p ? 'bg-[#111827] text-white' : 'bg-slate-100 text-[#475569] hover:text-[#111827]'
                  )}
                >
                  Page {p}
                </button>
                {!readOnly && p > 1 && activePage === p && (
                  <button
                    type="button"
                    onClick={() => deletePage(p)}
                    className="ml-1 p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                    title="Delete page"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                )}
              </div>
            ))}
            {!readOnly && (
              <button
                type="button"
                onClick={addPage}
                className="px-2 py-1 text-[#2563EB] hover:bg-[#EFF6FF] rounded-md font-medium inline-flex items-center gap-1 cursor-pointer shrink-0"
              >
                <Plus className="w-3 h-3" /> Add Page
              </button>
            )}
          </div>

          {!readOnly && selectedElementIds.length > 0 ? (
            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => alignSelectedElements('left', paper.widthMm, paper.heightMm)}
                className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                title={selectedElementIds.length > 1 ? 'Align Selection Left' : 'Align to Page Left'}
              >
                <AlignLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => alignSelectedElements('center', paper.widthMm, paper.heightMm)}
                className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                title={selectedElementIds.length > 1 ? 'Align Selection Center' : 'Center on Page'}
              >
                <AlignCenter className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => alignSelectedElements('right', paper.widthMm, paper.heightMm)}
                className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                title={selectedElementIds.length > 1 ? 'Align Selection Right' : 'Align to Page Right'}
              >
                <AlignRight className="w-3.5 h-3.5" />
              </button>
              <span className="h-3.5 w-px bg-slate-200 mx-0.5" />
              <button
                type="button"
                onClick={duplicateSelectedElements}
                className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                title="Duplicate (Ctrl+D)"
              >
                <Copy className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={deleteSelectedElements}
                className="p-1 text-slate-500 hover:text-[#DC2626] hover:bg-red-50 rounded cursor-pointer"
                title="Delete (Del)"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : (
            <div className="text-[11px] font-mono text-[#64748B] shrink-0">
              {paper.widthMm} × {paper.heightMm} mm ({paper.size})
            </div>
          )}
        </div>

        {/* Scrollable Canvas Viewport */}
        <div className="flex-1 overflow-auto p-8 flex justify-center items-start">
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={handleCanvasDrop}
            style={{ width: stageWidthPx, height: stageHeightPx }}
            className="bg-white shadow-md border border-slate-300 relative shrink-0"
          >
            <Stage
              ref={stageRef}
              width={stageWidthPx}
              height={stageHeightPx}
              onMouseDown={(e) => {
                if (e.target === e.target.getStage()) {
                  selectElements([]);
                }
              }}
            >
              <Layer>
                {/* Printable Margin Guide */}
                <Rect
                  x={mmToPx(paper.marginLeftMm, zoom)}
                  y={mmToPx(paper.marginTopMm, zoom)}
                  width={mmToPx(Math.max(10, paper.widthMm - paper.marginLeftMm - paper.marginRightMm), zoom)}
                  height={mmToPx(Math.max(10, paper.heightMm - paper.marginTopMm - paper.marginBottomMm), zoom)}
                  stroke="#E2E8F0"
                  strokeWidth={1}
                  dash={[6, 4]}
                  listening={false}
                />

                {/* Grid Lines */}
                {gridLines.map((gl) => (
                  <Line key={gl.key} points={gl.points} stroke="#F1F5F9" strokeWidth={1} listening={false} />
                ))}

                {/* Elements */}
                {pageElements.map((el) => (
                  <CanvasElementNode
                    key={el.id}
                    el={el}
                    zoom={zoom}
                    snapToGrid={snapToGrid}
                    gridSizeMm={gridSizeMm}
                    paper={paper}
                    pageElements={pageElements}
                    templateFont={styling?.fontFamily}
                    readOnly={readOnly}
                    onSelect={handleSelect}
                    onChange={updateDocumentElement}
                    onGuides={setGuides}
                  />
                ))}

                {/* Alignment Guides */}
                {guides.map((g, idx) =>
                  g.type === 'v' ? (
                    <Line
                      key={`gv-${idx}`}
                      points={[mmToPx(g.posMm, zoom), 0, mmToPx(g.posMm, zoom), stageHeightPx]}
                      stroke="#2563EB"
                      strokeWidth={1}
                      dash={[4, 2]}
                      listening={false}
                    />
                  ) : (
                    <Line
                      key={`gh-${idx}`}
                      points={[0, mmToPx(g.posMm, zoom), stageWidthPx, mmToPx(g.posMm, zoom)]}
                      stroke="#2563EB"
                      strokeWidth={1}
                      dash={[4, 2]}
                      listening={false}
                    />
                  )
                )}

                {!readOnly && (
                  <Transformer
                    ref={trRef}
                    rotateEnabled={false}
                    borderStroke="#2563EB"
                    anchorStroke="#2563EB"
                    anchorFill="#FFFFFF"
                    anchorSize={7}
                    boundBoxFunc={(oldBox, newBox) => (newBox.width < 12 || newBox.height < 4 ? oldBox : newBox)}
                  />
                )}
              </Layer>
            </Stage>
          </div>
        </div>
      </div>

      {/* RIGHT PANEL: Properties Inspector & Layer Manager */}
      <div className="col-span-3 border-l border-slate-200 bg-white flex flex-col min-h-0">
        <DocumentPropertiesInspector readOnly={readOnly} />
      </div>
    </div>
  );
}
