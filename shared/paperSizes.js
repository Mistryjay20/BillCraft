/**
 * Canonical physical document paper dimensions in millimeters (mm).
 * All document designer element coordinates (x, y, width, height) are stored
 * strictly in millimeters so screen zoom and PDF rendering remain identical.
 */

export const PAPER_PRESETS = {
  A4: {
    id: 'A4',
    label: 'A4 (210 × 297 mm)',
    widthMm: 210,
    heightMm: 297,
    marginTopMm: 12,
    marginRightMm: 12,
    marginBottomMm: 12,
    marginLeftMm: 12,
    category: 'standard',
  },
  A5: {
    id: 'A5',
    label: 'A5 (148 × 210 mm)',
    widthMm: 148,
    heightMm: 210,
    marginTopMm: 10,
    marginRightMm: 10,
    marginBottomMm: 10,
    marginLeftMm: 10,
    category: 'standard',
  },
  THERMAL_58: {
    id: 'THERMAL_58',
    label: 'Thermal 58mm',
    widthMm: 58,
    heightMm: 160,
    marginTopMm: 4,
    marginRightMm: 3,
    marginBottomMm: 6,
    marginLeftMm: 3,
    category: 'thermal',
  },
  THERMAL_80: {
    id: 'THERMAL_80',
    label: 'Thermal 80mm',
    widthMm: 80,
    heightMm: 210,
    marginTopMm: 5,
    marginRightMm: 4,
    marginBottomMm: 8,
    marginLeftMm: 4,
    category: 'thermal',
  },
  CUSTOM: {
    id: 'CUSTOM',
    label: 'Custom Dimensions',
    widthMm: 210,
    heightMm: 297,
    marginTopMm: 10,
    marginRightMm: 10,
    marginBottomMm: 10,
    marginLeftMm: 10,
    category: 'custom',
  },
};

export const BASE_PX_PER_MM = 3.7795275591; // 96 DPI CSS physical reference

export function mmToPx(mm, zoom = 1) {
  return Number(mm || 0) * BASE_PX_PER_MM * zoom;
}

export function pxToMm(px, zoom = 1) {
  return Number(px || 0) / (BASE_PX_PER_MM * zoom);
}

export function mmToPt(mm) {
  return Number(mm || 0) * 2.83464567;
}

export function getPaperDimensions(paperConfig) {
  const preset = PAPER_PRESETS[paperConfig?.size] || PAPER_PRESETS.A4;
  return {
    size: paperConfig?.size || preset.id,
    widthMm: Number(paperConfig?.widthMm || preset.widthMm),
    heightMm: Number(paperConfig?.heightMm || preset.heightMm),
    marginTopMm: Number(paperConfig?.marginTopMm ?? preset.marginTopMm),
    marginRightMm: Number(paperConfig?.marginRightMm ?? preset.marginRightMm),
    marginBottomMm: Number(paperConfig?.marginBottomMm ?? preset.marginBottomMm),
    marginLeftMm: Number(paperConfig?.marginLeftMm ?? preset.marginLeftMm),
  };
}
