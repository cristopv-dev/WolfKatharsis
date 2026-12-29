export type Severity = 'high' | 'medium' | 'low' | 'info';

export interface Finding {
  id: string;
  code: string;
  rule: string;
  category: string;
  column: string;
  severity: Severity;
  affected_count: number;
  description: string;
  explanation: string;
  recommendation: string;
  row_indices: number[];
  rows_truncated: boolean;
  key_columns: string[];
}

export interface ColumnProfile {
  name: string;
  inferred_type: string;
  row_count: number;
  missing_count: number;
  missing_percent: number;
  unique_count: number;
  cardinality: number | null;
  min_value: string | null;
  max_value: string | null;
  mean: number | null;
  median: number | null;
  std: number | null;
}

export interface QualityResult {
  has_result: boolean;
  file_name: string;
  source_type: string;
  sheet: string | null;
  rows: number;
  columns: number;
  generated_at: string;
  demo_active: boolean;
  components: {
    score: number;
    missing_ratio: number;
    duplicate_ratio: number;
    invalid_type_ratio: number;
    consistency_ratio: number;
  };
  findings: Finding[];
  column_profiles: ColumnProfile[];
  schema_mapping?: {
    mapping: Record<string, string>;
    confidence: Record<string, number>;
    method: string;
    model: string | null;
    model_status: string;
    header_row: number;
    summary_rows_removed: number;
    offline: boolean;
  };
  analysis_revision?: number;
  ambiguous_columns?: {
    column_index: number;
    source: string;
    reason: string;
    candidates: { field: string; score: number }[] | string[];
    samples: string[];
  }[];
  schema_overrides?: {
    column_index: number;
    source: string;
    decision: string;
    candidates: string[];
    reason: string;
  }[];
}

export interface OperationSpec {
  id: string;
  name: string;
  description: string;
  risk: string;
  reversible: boolean;
  recovery: string;
}

export interface HistoryRecord {
  id: number;
  file_name: string;
  source_type: string;
  sheet: string | null;
  rows: number;
  columns: number;
  score: number;
  issues_count: number;
  analyzed_at: string;
}
