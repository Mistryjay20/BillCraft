import { useState, useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link2, AlertTriangle, CheckCircle2, Plus, Trash2 } from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { useBuilderStore } from '../../stores/useBuilderStore.js';
import { SYSTEM_BINDINGS, resolveBoundCustomValues, validateTemplateSchema, flattenFormFields } from '../../../shared/templateSchema.js';
import { DynamicFormRenderer } from '../form-builder/DynamicFormRenderer.jsx';
import { DocumentPreviewRenderer } from '../../components/DocumentPreviewRenderer.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Select, Input } from '../../components/ui/Input.jsx';
import { Button } from '../../components/ui/Button.jsx';

export function DataBindingPanel({ readOnly = false }) {
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const {
    documentType,
    paperConfig,
    formFields,
    documentElements,
    bindings,
    styling,
    setBindings,
  } = useBuilderStore();

  const { data: settingsData } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/settings`),
    enabled: Boolean(activeOrgId),
  });

  const [liveFormValues, setLiveFormValues] = useState({});
  const [newFormFieldId, setNewFormFieldId] = useState('');
  const [newDocVar, setNewDocVar] = useState('');

  const flatFields = flattenFormFields(formFields).map((x) => x.field);

  useEffect(() => {
    const init = {};
    for (const f of flatFields) {
      if (f.defaultValue !== undefined && f.defaultValue !== '') {
        init[f.fieldId] = f.defaultValue;
      }
    }
    setLiveFormValues((prev) => ({ ...init, ...prev }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formFields]);

  const validation = validateTemplateSchema({
    documentType,
    paperConfig,
    formFields,
    documentElements,
    bindings,
  });

  const resolvedCustomFields = resolveBoundCustomValues({
    formFields,
    bindings,
    values: liveFormValues,
    contextData: { subtotal: 10000, discount: 0 },
  });

  const handleAddBinding = () => {
    if (readOnly || !newFormFieldId || !newDocVar) return;
    const filtered = bindings.filter((b) => b.documentVariable !== newDocVar);
    setBindings([...filtered, { formFieldId: newFormFieldId, documentVariable: newDocVar.replace(/[^a-zA-Z0-9_]/g, '_') }]);
    setNewFormFieldId('');
    setNewDocVar('');
  };

  return (
    <div className="flex-1 overflow-y-auto p-6 bg-[#F8FAFC]">
      <div className="max-w-[1400px] mx-auto grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Field Mapping & Live Form Input */}
        <div className="lg:col-span-5 space-y-5">
          {/* Schema & Binding Validation Status */}
          <Card className="p-4">
            <div className="flex items-start gap-3">
              {validation.valid ? (
                <CheckCircle2 className="w-5 h-5 text-[#16A34A] shrink-0 mt-0.5" />
              ) : (
                <AlertTriangle className="w-5 h-5 text-[#D97706] shrink-0 mt-0.5" />
              )}
              <div className="text-xs space-y-1">
                <div className="font-semibold text-[#111827]">
                  {validation.valid
                    ? 'All Form Fields & Document Bindings Validated'
                    : 'Binding or Schema Validation Warnings'}
                </div>
                {validation.errors.map((err, i) => (
                  <div key={i} className="text-[#DC2626]">{err}</div>
                ))}
                {validation.missingBindings.map((m, i) => (
                  <div key={i} className="text-[#D97706]">
                    Element "{m.elementLabel}" references unbound variable <span className="font-mono">{`{{${m.token}}}`}</span>
                  </div>
                ))}
              </div>
            </div>
          </Card>

          {/* Field Mapping Interface */}
          <Card>
            <CardHeader
              title="Form-to-Document Field Mapping"
              subtitle="Connect custom form fields to {{document_variables}}"
            />
            <div className="p-4 space-y-3">
              <div className="space-y-2">
                {bindings.map((b, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-2 px-3 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono font-medium text-[#111827] truncate">{b.formFieldId}</span>
                      <Link2 className="w-3.5 h-3.5 text-[#2563EB] shrink-0" />
                      <span className="font-mono text-[#2563EB] truncate">{`{{${b.documentVariable}}}`}</span>
                    </div>
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => setBindings(bindings.filter((_, i) => i !== idx))}
                        className="p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                ))}
                {bindings.length === 0 && (
                  <p className="text-xs text-[#64748B]">No explicit mappings added yet. Fields with matching IDs auto-bind.</p>
                )}
              </div>

              {!readOnly && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100">
                  <Select value={newFormFieldId} onChange={(e) => setNewFormFieldId(e.target.value)} className="h-8 text-xs">
                    <option value="">Select form field...</option>
                    {flatFields.map((f) => (
                      <option key={f.id} value={f.fieldId}>
                        {f.label} ({f.fieldId})
                      </option>
                    ))}
                  </Select>
                  <div className="flex items-center gap-1.5">
                    <Input
                      value={newDocVar}
                      onChange={(e) => setNewDocVar(e.target.value)}
                      placeholder="doc variable (e.g. customer_po)"
                      className="h-8 text-xs font-mono"
                      list="system-binding-vars"
                    />
                    <datalist id="system-binding-vars">
                      {SYSTEM_BINDINGS.map((b) => (
                        <option key={b.key} value={b.key} />
                      ))}
                    </datalist>
                    <Button size="sm" onClick={handleAddBinding} className="h-8 px-2.5">
                      <Plus className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </Card>

          {/* Interactive Live Form Tester */}
          <Card>
            <CardHeader
              title="Live Binding Test Form"
              subtitle="Type values below to watch the document preview update automatically"
            />
            <div className="p-4">
              <DynamicFormRenderer
                formFields={formFields}
                values={liveFormValues}
                onChange={setLiveFormValues}
              />
            </div>
          </Card>
        </div>

        {/* Right: Live Bound Document Preview */}
        <div className="lg:col-span-7">
          <Card className="p-6 bg-slate-100 overflow-auto max-h-[80vh]">
            <DocumentPreviewRenderer
              template={{ paperConfig, formFields, documentElements, bindings, styling }}
              snapshot={{
                business: settingsData?.businessProfile || {},
                customFields: resolvedCustomFields,
              }}
              zoom={0.78}
            />
          </Card>
        </div>
      </div>
    </div>
  );
}
