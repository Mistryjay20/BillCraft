import { useEffect, useRef, useState } from 'react';
import { Eraser, Check, PenTool, Loader2, Trash2 } from 'lucide-react';
import { isFileReferenceValue } from '../../../shared/templateSchema.js';
import { AuthStorageImage } from './AuthStorageImage.jsx';
import { Input } from './Input.jsx';

export function SignaturePad({
  value,
  onChange,
  onUploadSignature,
  mode = 'draw',
  placeholder = 'Authorized Signatory Name',
}) {
  const canvasRef = useRef(null);
  const drawingRef = useRef(false);
  const [hasStrokes, setHasStrokes] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [inputTab, setInputTab] = useState(mode === 'type' ? 'type' : 'draw');

  const hasSavedImage = isFileReferenceValue(value) || (typeof value === 'string' && value.startsWith('data:image/'));
  const savedImageSrc = isFileReferenceValue(value)
    ? value.url || value.dataUrl
    : typeof value === 'string' && value.startsWith('data:image/')
      ? value
      : '';

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 2.2;
    ctx.strokeStyle = '#0F172A';
  }, [hasSavedImage, inputTab]);

  const getCoords = (e) => {
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return {
      x: (e.clientX - rect.left) * scaleX,
      y: (e.clientY - rect.top) * scaleY,
    };
  };

  const handlePointerDown = (e) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    canvas.setPointerCapture?.(e.pointerId);
    const ctx = canvas.getContext('2d');
    const { x, y } = getCoords(e);
    ctx.beginPath();
    ctx.moveTo(x, y);
    drawingRef.current = true;
    setHasStrokes(true);
    setUploadError('');
  };

  const handlePointerMove = (e) => {
    if (!drawingRef.current || !canvasRef.current) return;
    const ctx = canvasRef.current.getContext('2d');
    const { x, y } = getCoords(e);
    ctx.lineTo(x, y);
    ctx.stroke();
  };

  const handlePointerUp = () => {
    drawingRef.current = false;
  };

  const handleClearCanvas = () => {
    const canvas = canvasRef.current;
    if (canvas) {
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
    setHasStrokes(false);
    setUploadError('');
    if (hasSavedImage) onChange('');
  };

  const handleApplySignature = async () => {
    const canvas = canvasRef.current;
    if (!canvas || !hasStrokes) return;
    const dataUrl = canvas.toDataURL('image/png');
    if (onUploadSignature) {
      setUploading(true);
      setUploadError('');
      try {
        const ref = await onUploadSignature(dataUrl);
        onChange(ref);
      } catch (err) {
        setUploadError(err?.message || 'Failed to upload signature.');
      } finally {
        setUploading(false);
      }
    } else {
      onChange({
        fileName: 'signature.png',
        mimeType: 'image/png',
        dataUrl,
      });
    }
  };

  return (
    <div className="space-y-2">
      {mode === 'both' && !hasSavedImage && (
        <div className="inline-flex items-center gap-1 p-0.5 bg-slate-100 rounded-md text-[11px]">
          <button
            type="button"
            onClick={() => setInputTab('draw')}
            className={`px-2 py-1 rounded font-medium cursor-pointer ${inputTab === 'draw' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'}`}
          >
            Draw Pad
          </button>
          <button
            type="button"
            onClick={() => setInputTab('type')}
            className={`px-2 py-1 rounded font-medium cursor-pointer ${inputTab === 'type' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'}`}
          >
            Type Name
          </button>
        </div>
      )}

      {hasSavedImage ? (
        <div className="border border-slate-200 rounded-lg bg-white p-2.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <AuthStorageImage
              src={savedImageSrc}
              alt="Saved Signature"
              className="h-14 w-36 object-contain bg-slate-50 border border-slate-200 rounded px-1"
            />
            <div className="text-[11px] text-[#475569] min-w-0">
              <div className="font-medium text-[#111827] truncate">
                {value?.fileName || 'Digital Signature'}
              </div>
              <div className="text-[#16A34A] font-medium">Signature saved &amp; attached</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              onChange('');
              setHasStrokes(false);
            }}
            className="px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:text-[#DC2626] border border-slate-200 rounded-md inline-flex items-center gap-1 cursor-pointer shrink-0"
          >
            <Trash2 className="w-3.5 h-3.5" /> Re-sign
          </button>
        </div>
      ) : inputTab === 'type' ? (
        <div>
          <Input
            type="text"
            value={typeof value === 'string' ? value : ''}
            placeholder={placeholder}
            onChange={(e) => onChange(e.target.value)}
          />
          {typeof value === 'string' && value && (
            <div className="mt-1.5 px-3 py-1.5 bg-slate-50 border border-dashed border-slate-300 rounded text-sm italic font-serif text-[#111827]">
              {value}
            </div>
          )}
        </div>
      ) : (
        <div className="border border-slate-200 rounded-lg bg-slate-50/70 p-2 space-y-2">
          <div className="relative bg-white border border-dashed border-slate-300 rounded-md overflow-hidden">
            <canvas
              ref={canvasRef}
              width={480}
              height={130}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerLeave={handlePointerUp}
              className="w-full h-28 touch-none cursor-crosshair block"
            />
            {!hasStrokes && (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-400 gap-1.5">
                <PenTool className="w-3.5 h-3.5" /> Draw signature here
              </div>
            )}
          </div>
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={handleClearCanvas}
              disabled={!hasStrokes || uploading}
              className="px-2.5 py-1 text-xs font-medium text-[#475569] hover:text-[#111827] bg-white border border-slate-200 rounded-md inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
            >
              <Eraser className="w-3 h-3" /> Clear
            </button>
            <button
              type="button"
              onClick={handleApplySignature}
              disabled={!hasStrokes || uploading}
              className="px-3 py-1 text-xs font-medium bg-[#111827] text-white hover:bg-slate-800 rounded-md inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
            >
              {uploading ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
              {uploading ? 'Saving...' : 'Save Signature'}
            </button>
          </div>
          {uploadError && <div className="text-[11px] text-[#DC2626]">{uploadError}</div>}
        </div>
      )}
    </div>
  );
}
