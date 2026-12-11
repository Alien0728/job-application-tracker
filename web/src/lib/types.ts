export const STAGE_KEYS = ['wish', 'applied', 'review', 'assess', 'interview', 'offer', 'rejected', 'filled', 'closed'] as const;
export type Status = (typeof STAGE_KEYS)[number];

export const MODES = [
  { k: 'onsite', n: 'On-site' },
  { k: 'hybrid', n: 'Hybrid' },
  { k: 'remote', n: 'Remote' },
] as const;
export type WorkMode = (typeof MODES)[number]['k'];
export const DEFAULT_MODE: WorkMode = 'onsite';

export const JOB_TYPES = [
  { k: 'fulltime', n: 'Full-time' },
  { k: 'contract', n: 'Contract' },
] as const;
export type JobType = (typeof JOB_TYPES)[number]['k'];
export const DEFAULT_TYPE: JobType = 'fulltime';
export const MAX_MONTHS = 120;

// 从职位链接读出来、可以自动填进表单的内容（/api/job-info）
export type JobInfoField = 'company' | 'role' | 'location' | 'salary' | 'channel';
export interface JobInfo {
  url: string;
  channel: string;
  fields: Partial<Record<JobInfoField, string>> & { workMode?: WorkMode; jobType?: JobType };
  source: 'jsonld' | 'linkedin' | 'meta' | 'none';
}

export interface HistoryEntry {
  status: Status;
  at: string;
}

export interface Application {
  id: string;
  company: string;
  role: string;
  location: string;
  channel: string;
  salary: string;
  appliedAt: string;
  url: string;
  resume: string;
  contact: string;
  nextStep: string;
  nextDate: string;
  notes: string;
  status: Status;
  workMode: WorkMode;
  jobType: JobType;
  contractMonths: number | string | null;
  history: HistoryEntry[];
  views: string[];
  createdAt: string;
  updatedAt: string;
}

// 编辑窗口里的文字输入框（id 是 f-<名字>）
export const FIELDS = [
  'company', 'role', 'location', 'channel', 'salary', 'appliedAt', 'url',
  'resume', 'contact', 'nextStep', 'nextDate', 'notes', 'contractMonths',
] as const;
export type Field = (typeof FIELDS)[number];

export type FormValues = Record<Field, string> & {
  status: Status;
  workMode: WorkMode;
  jobType: JobType;
  views: string[];
};

// 保存编辑时按字段合并的 key
export const FORM_KEYS = [...FIELDS, 'status', 'workMode', 'jobType'] as const;
export type FormKey = (typeof FORM_KEYS)[number];
