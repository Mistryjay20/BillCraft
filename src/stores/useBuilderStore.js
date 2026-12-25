import { create } from 'zustand';
import { PAPER_PRESETS } from '../../shared/paperSizes.js';

function cloneSnapshot(state) {
  return {
    paperConfig: structuredClone(state.paperConfig),
    formFields: structuredClone(state.formFields),
    documentElements: structuredClone(state.documentElements),
    bindings: structuredClone(state.bindings),
    styling: structuredClone(state.styling),
  };
}

export function findFormFieldById(formFields, id) {
  if (!id || !Array.isArray(formFields)) return null;
  for (const field of formFields) {
    if (!field) continue;
    if (field.id === id) return field;
    if (Array.isArray(field.children) && field.children.length > 0) {
      const found = findFormFieldById(field.children, id);
      if (found) return found;
    }
  }
  return null;
}

function cloneFieldTreeWithUniqueIds(node, existingIds) {
  const clone = structuredClone(node);
  const baseId = `${clone.fieldId || 'field'}_copy`;
  let uniqueFieldId = baseId;
  let counter = 1;
  while (existingIds.has(uniqueFieldId)) {
    uniqueFieldId = `${baseId}_${counter++}`;
  }
  existingIds.add(uniqueFieldId);
  clone.id = `ff_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
  clone.fieldId = uniqueFieldId;
  clone.name = uniqueFieldId;
  if (clone.label) clone.label = `${clone.label} (Copy)`;
  if (Array.isArray(clone.children)) {
    clone.children = clone.children.map((child) => cloneFieldTreeWithUniqueIds(child, existingIds));
  }
  return clone;
}

export const useBuilderStore = create((set, get) => ({
  templateId: null,
  name: '',
  description: '',
  documentType: 'gst_invoice',
  currentVersion: 1,
  paperConfig: { ...PAPER_PRESETS.A4 },
  formFields: [],
  documentElements: [],
  bindings: [],
  styling: { accentColor: '#2563EB', fontFamily: 'Plus Jakarta Sans', showGrid: true },

  mode: 'document', // 'form' | 'document' | 'bindings' | 'preview'
  activePage: 1,
  zoom: 0.85,
  showGrid: true,
  snapToGrid: true,
  gridSizeMm: 5,

  selectedFormFieldId: null,
  selectedElementIds: [],
  clipboardElements: [],

  past: [],
  future: [],
  isDirty: false,

  loadTemplate: (tpl) =>
    set({
      templateId: tpl.id,
      name: tpl.name || 'Untitled Template',
      description: tpl.description || '',
      documentType: tpl.documentType || 'gst_invoice',
      currentVersion: tpl.currentVersion || 1,
      paperConfig: tpl.paperConfig || { ...PAPER_PRESETS.A4 },
      formFields: Array.isArray(tpl.formFields) ? tpl.formFields : [],
      documentElements: Array.isArray(tpl.documentElements) ? tpl.documentElements : [],
      bindings: Array.isArray(tpl.bindings) ? tpl.bindings : [],
      styling: tpl.styling || { accentColor: '#2563EB', fontFamily: 'Plus Jakarta Sans', showGrid: true },
      activePage: 1,
      selectedFormFieldId: tpl.formFields?.[0]?.id || null,
      selectedElementIds: [],
      past: [],
      future: [],
      isDirty: false,
    }),

  setMode: (mode) => set({ mode }),
  setZoom: (zoom) => set({ zoom: Math.min(2, Math.max(0.4, Number(zoom))) }),
  setShowGrid: (showGrid) => set({ showGrid }),
  setSnapToGrid: (snapToGrid) => set({ snapToGrid }),
  setActivePage: (activePage) => set({ activePage, selectedElementIds: [] }),

  setMeta: (patch) => set((state) => ({ ...state, ...patch, isDirty: true })),

  pushHistory: () => {
    const snap = cloneSnapshot(get());
    set((state) => ({
      past: [...state.past.slice(-39), snap],
      future: [],
      isDirty: true,
    }));
  },

  undo: () => {
    const { past, future } = get();
    if (past.length === 0) return;
    const prev = past[past.length - 1];
    const current = cloneSnapshot(get());
    set({
      ...prev,
      past: past.slice(0, -1),
      future: [current, ...future].slice(0, 40),
      selectedElementIds: [],
      isDirty: true,
    });
  },

  redo: () => {
    const { past, future } = get();
    if (future.length === 0) return;
    const next = future[0];
    const current = cloneSnapshot(get());
    set({
      ...next,
      past: [...past, current].slice(-40),
      future: future.slice(1),
      selectedElementIds: [],
      isDirty: true,
    });
  },

  setPaperConfig: (paperConfig) => {
    get().pushHistory();
    set({ paperConfig });
  },

  // Form Builder Actions
  selectFormField: (id) => set({ selectedFormFieldId: id }),

  addFormField: (field, insertIndex = -1) => {
    get().pushHistory();
    set((state) => {
      const existingIds = new Set();
      const collectIds = (list) => {
        for (const f of list || []) {
          if (f.fieldId) existingIds.add(f.fieldId);
          if (Array.isArray(f.children)) collectIds(f.children);
        }
      };
      collectIds(state.formFields);

      let uniqueFieldId = field.fieldId;
      let counter = 1;
      while (existingIds.has(uniqueFieldId)) {
        uniqueFieldId = `${field.fieldId}_${counter++}`;
      }
      const nextField = { ...field, fieldId: uniqueFieldId, name: uniqueFieldId };
      const next = [...state.formFields];
      if (insertIndex >= 0 && insertIndex <= next.length) {
        next.splice(insertIndex, 0, nextField);
      } else {
        next.push(nextField);
      }
      return { formFields: next, selectedFormFieldId: nextField.id };
    });
  },

  addChildFormField: (parentId, childField) => {
    get().pushHistory();
    set((state) => {
      const existingIds = new Set();
      const collectIds = (list) => {
        for (const f of list || []) {
          if (f.fieldId) existingIds.add(f.fieldId);
          if (Array.isArray(f.children)) collectIds(f.children);
        }
      };
      collectIds(state.formFields);

      let uniqueFieldId = childField.fieldId;
      let counter = 1;
      while (existingIds.has(uniqueFieldId)) {
        uniqueFieldId = `${childField.fieldId}_${counter++}`;
      }
      const nextChild = { ...childField, fieldId: uniqueFieldId, name: uniqueFieldId };

      const attachChild = (list) =>
        list.map((f) => {
          if (f.id === parentId) {
            return { ...f, children: [...(Array.isArray(f.children) ? f.children : []), nextChild] };
          }
          if (Array.isArray(f.children)) {
            return { ...f, children: attachChild(f.children) };
          }
          return f;
        });

      return { formFields: attachChild(state.formFields), selectedFormFieldId: nextChild.id };
    });
  },

  updateFormField: (id, patch) => {
    get().pushHistory();
    const updateTree = (list) =>
      list.map((f) => {
        if (f.id === id) return { ...f, ...patch };
        if (Array.isArray(f.children)) return { ...f, children: updateTree(f.children) };
        return f;
      });
    set((state) => ({
      formFields: updateTree(state.formFields),
    }));
  },

  reorderFormFields: (oldIndex, newIndex) => {
    if (oldIndex === newIndex) return;
    get().pushHistory();
    set((state) => {
      const list = [...state.formFields];
      const [moved] = list.splice(oldIndex, 1);
      list.splice(newIndex, 0, moved);
      return { formFields: list };
    });
  },

  reorderChildFormFields: (parentId, oldIndex, newIndex) => {
    if (oldIndex === newIndex) return;
    get().pushHistory();
    const reorderTree = (list) =>
      list.map((f) => {
        if (f.id === parentId && Array.isArray(f.children)) {
          const nextChildren = [...f.children];
          if (oldIndex < 0 || oldIndex >= nextChildren.length || newIndex < 0 || newIndex >= nextChildren.length) {
            return f;
          }
          const [moved] = nextChildren.splice(oldIndex, 1);
          nextChildren.splice(newIndex, 0, moved);
          return { ...f, children: nextChildren };
        }
        if (Array.isArray(f.children)) {
          return { ...f, children: reorderTree(f.children) };
        }
        return f;
      });
    set((state) => ({ formFields: reorderTree(state.formFields) }));
  },

  duplicateFormField: (id) => {
    const state = get();
    const existingIds = new Set();
    const collectIds = (list) => {
      for (const f of list || []) {
        if (f.fieldId) existingIds.add(f.fieldId);
        if (Array.isArray(f.children)) collectIds(f.children);
      }
    };
    collectIds(state.formFields);

    let duplicatedId = null;
    const insertClone = (list) => {
      const next = [];
      for (const item of list) {
        if (item.id === id) {
          const cloned = cloneFieldTreeWithUniqueIds(item, existingIds);
          duplicatedId = cloned.id;
          next.push(item, cloned);
        } else if (Array.isArray(item.children)) {
          next.push({ ...item, children: insertClone(item.children) });
        } else {
          next.push(item);
        }
      }
      return next;
    };

    get().pushHistory();
    const nextFields = insertClone(state.formFields);
    set({
      formFields: nextFields,
      ...(duplicatedId ? { selectedFormFieldId: duplicatedId } : {}),
    });
  },

  deleteFormField: (id) => {
    get().pushHistory();
    const removeFromTree = (list) =>
      list
        .filter((f) => f.id !== id)
        .map((f) => (Array.isArray(f.children) ? { ...f, children: removeFromTree(f.children) } : f));
    set((state) => ({
      formFields: removeFromTree(state.formFields),
      selectedFormFieldId: state.selectedFormFieldId === id ? null : state.selectedFormFieldId,
    }));
  },

  // Document Canvas Actions
  selectElements: (ids) => set({ selectedElementIds: ids }),

  addDocumentElement: (el) => {
    get().pushHistory();
    set((state) => ({
      documentElements: [...state.documentElements, { ...el, page: el.page || state.activePage }],
      selectedElementIds: [el.id],
    }));
  },

  updateDocumentElement: (id, patch, recordHistory = true) => {
    if (recordHistory) get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.map((el) =>
        el.id === id ? { ...el, ...patch, style: patch.style ? { ...(el.style || {}), ...patch.style } : el.style } : el
      ),
      isDirty: true,
    }));
  },

  deleteDocumentElement: (id) => {
    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.filter((el) => el.id !== id),
      selectedElementIds: state.selectedElementIds.filter((sid) => sid !== id),
    }));
  },

  deleteSelectedElements: () => {
    const selected = new Set(get().selectedElementIds);
    if (selected.size === 0) return;
    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.filter((el) => !selected.has(el.id)),
      selectedElementIds: [],
    }));
  },

  duplicateSelectedElements: () => {
    const selected = new Set(get().selectedElementIds);
    if (selected.size === 0) return;
    get().pushHistory();
    set((state) => {
      const clones = state.documentElements
        .filter((el) => selected.has(el.id))
        .map((el) => ({
          ...structuredClone(el),
          id: `el_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
          x: Number(el.x || 0) + 5,
          y: Number(el.y || 0) + 5,
        }));
      return {
        documentElements: [...state.documentElements, ...clones],
        selectedElementIds: clones.map((c) => c.id),
      };
    });
  },

  copySelection: () => {
    const selected = new Set(get().selectedElementIds);
    const items = get().documentElements.filter((el) => selected.has(el.id));
    if (items.length > 0) set({ clipboardElements: structuredClone(items) });
  },

  pasteSelection: () => {
    const clip = get().clipboardElements;
    if (!clip || clip.length === 0) return;
    get().pushHistory();
    set((state) => {
      const clones = clip.map((el) => ({
        ...structuredClone(el),
        id: `el_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        page: state.activePage,
        x: Number(el.x || 0) + 6,
        y: Number(el.y || 0) + 6,
      }));
      return {
        documentElements: [...state.documentElements, ...clones],
        selectedElementIds: clones.map((c) => c.id),
      };
    });
  },

  reorderElementLayer: (id, direction) => {
    get().pushHistory();
    set((state) => {
      const list = [...state.documentElements];
      const idx = list.findIndex((e) => e.id === id);
      if (idx === -1) return {};
      let target = idx;
      if (direction === 'up') target = Math.min(list.length - 1, idx + 1);
      else if (direction === 'down') target = Math.max(0, idx - 1);
      else if (direction === 'top') target = list.length - 1;
      else if (direction === 'bottom') target = 0;
      if (target === idx) return {};
      const [item] = list.splice(idx, 1);
      list.splice(target, 0, item);
      return { documentElements: list };
    });
  },

  bringToFront: (id) => get().reorderElementLayer(id, 'top'),
  sendToBack: (id) => get().reorderElementLayer(id, 'bottom'),

  updateSelectedElements: (patch) => {
    const selected = new Set(get().selectedElementIds);
    if (selected.size === 0) return;
    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.map((el) =>
        selected.has(el.id)
          ? { ...el, ...patch, style: patch.style ? { ...(el.style || {}), ...patch.style } : el.style }
          : el
      ),
      isDirty: true,
    }));
  },

  alignSelectedElements: (mode, paperWidthMm = 210, paperHeightMm = 297) => {
    const selectedIds = get().selectedElementIds;
    if (!selectedIds || selectedIds.length === 0) return;
    const selectedSet = new Set(selectedIds);
    const items = get().documentElements.filter((el) => selectedSet.has(el.id) && !el.locked);
    if (items.length === 0) return;

    const minX = items.length === 1 ? 0 : Math.min(...items.map((e) => Number(e.x || 0)));
    const maxX = items.length === 1 ? paperWidthMm : Math.max(...items.map((e) => Number(e.x || 0) + Number(e.width || 0)));
    const centerX = (minX + maxX) / 2;

    const minY = items.length === 1 ? 0 : Math.min(...items.map((e) => Number(e.y || 0)));
    const maxY = items.length === 1 ? paperHeightMm : Math.max(...items.map((e) => Number(e.y || 0) + Number(e.height || 0)));
    const centerY = (minY + maxY) / 2;

    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.map((el) => {
        if (!selectedSet.has(el.id) || el.locked) return el;
        const w = Number(el.width || 0);
        const h = Number(el.height || 0);
        let nextX = Number(el.x || 0);
        let nextY = Number(el.y || 0);
        if (mode === 'left') nextX = minX;
        else if (mode === 'center') nextX = centerX - w / 2;
        else if (mode === 'right') nextX = maxX - w;
        else if (mode === 'top') nextY = minY;
        else if (mode === 'middle') nextY = centerY - h / 2;
        else if (mode === 'bottom') nextY = maxY - h;
        return {
          ...el,
          x: Math.max(0, Math.round(nextX * 10) / 10),
          y: Math.max(0, Math.round(nextY * 10) / 10),
        };
      }),
      isDirty: true,
    }));
  },

  nudgeSelectedElements: (dxMm, dyMm) => {
    const selected = new Set(get().selectedElementIds);
    if (selected.size === 0) return;
    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements.map((el) =>
        selected.has(el.id) && !el.locked
          ? { ...el, x: Math.max(0, Math.round((Number(el.x || 0) + dxMm) * 10) / 10), y: Math.max(0, Math.round((Number(el.y || 0) + dyMm) * 10) / 10) }
          : el
      ),
    }));
  },

  // Bindings
  setBindings: (bindings) => {
    get().pushHistory();
    set({ bindings });
  },

  addPage: () => {
    const pages = get().documentElements.map((e) => Number(e.page || 1));
    const maxPage = Math.max(1, ...pages, get().activePage);
    set({ activePage: maxPage + 1, selectedElementIds: [] });
  },

  deletePage: (pageNum) => {
    if (pageNum <= 1) return;
    get().pushHistory();
    set((state) => ({
      documentElements: state.documentElements
        .filter((e) => Number(e.page || 1) !== pageNum)
        .map((e) => (Number(e.page || 1) > pageNum ? { ...e, page: Number(e.page) - 1 } : e)),
      activePage: Math.max(1, pageNum - 1),
      selectedElementIds: [],
    }));
  },
}));
