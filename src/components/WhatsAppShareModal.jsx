import { useState } from 'react';
import { toast } from 'sonner';
import { MessageCircle, Download, ExternalLink, Info } from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../services/api.js';
import { Modal } from './ui/Modal.jsx';
import { Button } from './ui/Button.jsx';
import { Field, Input } from './ui/Input.jsx';

export function WhatsAppShareModal({ open, onClose, documentId, documentNumber, kind = 'invoice', defaultPhone = '' }) {
  const [phone, setPhone] = useState(defaultPhone);
  const [shareResult, setShareResult] = useState(null);
  const [loading, setLoading] = useState(false);

  const handlePrepare = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiRequest(`/documents/${documentId}/share`, {
        method: 'POST',
        body: { phone, kind },
      });
      setShareResult(res);
      toast.success('PDF generated & WhatsApp message prepared');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadPdf = async () => {
    try {
      await downloadDocumentPdf(documentId, kind, `${documentNumber}.pdf`);
      toast.success(`Downloaded ${documentNumber}.pdf`);
    } catch (err) {
      toast.error(err.message);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Share ${documentNumber} via WhatsApp`}
      subtitle="Generates the latest PDF and prepares a pre-filled WhatsApp message for the customer."
      maxWidth="max-w-lg"
    >
      <div className="space-y-4">
        <form onSubmit={handlePrepare} className="space-y-3">
          <Field label="Customer WhatsApp Number" required>
            <Input
              required
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Phone Number"
              className="font-mono"
            />
          </Field>
          <div className="flex items-center gap-2">
            <Button type="submit" disabled={loading}>
              <MessageCircle className="w-4 h-4" />
              {loading ? 'Preparing PDF & Message...' : 'Prepare PDF & WhatsApp Message'}
            </Button>
            <Button type="button" variant="secondary" onClick={handleDownloadPdf}>
              <Download className="w-4 h-4" />
              Download PDF
            </Button>
          </div>
        </form>

        {shareResult && (
          <div className="space-y-3 pt-3 border-t border-slate-100">
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs text-[#111827] whitespace-pre-wrap">
              {shareResult.message}
            </div>
            <div className="p-3 bg-blue-50 border border-blue-200 rounded-lg text-xs text-[#1E40AF] flex items-start gap-2">
              <Info className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{shareResult.note}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <Button variant="secondary" size="sm" onClick={handleDownloadPdf}>
                <Download className="w-3.5 h-3.5" />
                Save {shareResult.fileName}
              </Button>
              <a
                href={shareResult.whatsappUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="h-9 px-4 bg-[#16A34A] hover:bg-[#15803D] text-white text-sm font-medium rounded-lg inline-flex items-center gap-2 transition-colors"
              >
                Open WhatsApp Chat
                <ExternalLink className="w-4 h-4" />
              </a>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
