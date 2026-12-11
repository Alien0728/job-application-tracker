import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { applyEdits, clashes, fieldsOf, fillFromJob, guessMode, isOpen, mergeViews, monthsOf, regionOf, statusPatch, wasSent } from './records';
import { sortRows, nextSort } from './sort';
import type { Application, FormValues } from './types';

const TODAY = '2026-03-10';
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(2026, 2, 10, 12)); });
afterEach(() => { vi.useRealTimers(); });

const app = (over: Partial<Application> = {}): Application => ({
  id: 'a1', company: 'Acme', role: 'Dev', location: '', channel: '', salary: '', appliedAt: '', url: '', resume: '',
  contact: '', nextStep: '', nextDate: '', notes: '', status: 'wish', workMode: 'onsite', jobType: 'fulltime',
  contractMonths: null, history: [{ status: 'wish', at: '2026-03-01' }], views: [], createdAt: '2026-03-01T00:00:00Z',
  updatedAt: '2026-03-01T00:00:00Z', ...over,
});
const form = (a: Application, over: Partial<FormValues> = {}): FormValues => ({
  company: a.company, role: a.role, location: a.location, channel: a.channel, salary: a.salary, appliedAt: a.appliedAt,
  url: a.url, resume: a.resume, contact: a.contact, nextStep: a.nextStep, nextDate: a.nextDate, notes: a.notes,
  contractMonths: a.contractMonths == null ? '' : String(a.contractMonths), status: a.status, workMode: a.workMode,
  jobType: a.jobType, views: [...a.views], ...over,
});

describe('statusPatch', () => {
  it('fills an empty applied date once the application is sent', () => {
    expect(statusPatch(app(), 'applied')).toEqual({
      status: 'applied', appliedAt: TODAY, history: [{ status: 'wish', at: '2026-03-01' }, { status: 'applied', at: TODAY }],
    });
  });
  it('never touches an existing applied date, and records a backdated first "applied" on that date', () => {
    const p = statusPatch(app({ appliedAt: '2026-03-05' }), 'applied');
    expect(p.appliedAt).toBeUndefined();
    expect(p.history.at(-1)).toEqual({ status: 'applied', at: '2026-03-05' });
  });
  it('does not fill a date for wish, closed or a job that closed', () => {
    expect(statusPatch(app(), 'closed').appliedAt).toBeUndefined();
    expect(statusPatch(app(), 'filled').appliedAt).toBeUndefined();
  });
  it('keeps the applied date when the job closes after applying', () => {
    const a = app({ status: 'applied', appliedAt: '2026-03-02' });
    const out = applyEdits(a, form(a, { status: 'filled' }), a);
    expect(out.appliedAt).toBe('2026-03-02');
    expect(out.history.at(-1)).toEqual({ status: 'filled', at: TODAY });
  });
});

describe('job closed', () => {
  it('is an ended status', () => {
    expect(isOpen(app({ status: 'filled' }))).toBe(false);
    expect(isOpen(app({ status: 'review' }))).toBe(true);
  });
  it('counts as sent only if it was applied for', () => {
    expect(wasSent(app({ status: 'filled', appliedAt: '2026-03-02' }))).toBe(true);
    expect(wasSent(app({ status: 'filled' }))).toBe(false);
    expect(wasSent(app({ status: 'closed' }))).toBe(false);
    expect(wasSent(app({ status: 'interview', appliedAt: '' }))).toBe(true);
    expect(wasSent(app({ status: 'wish', appliedAt: '2026-03-02' }))).toBe(false);
  });
});

describe('fillFromJob', () => {
  it('fills only empty fields and reports which', () => {
    const values = { ...fieldsOf(null), role: 'My own title', location: '  ' };
    const { values: out, filled } = fillFromJob(values, { company: 'StarHub', role: 'Web Developer', location: 'Singapore', channel: 'LinkedIn' });
    expect(filled).toEqual(['company', 'location', 'channel']);
    expect(out).toMatchObject({ company: 'StarHub', role: 'My own title', location: 'Singapore', channel: 'LinkedIn', salary: '' });
  });
  it('returns the same object when nothing changes', () => {
    const values = { ...fieldsOf(null), company: 'Acme' };
    expect(fillFromJob(values, { company: 'Other' }).values).toBe(values);
  });
});

describe('merging edits from two tabs', () => {
  it('merges views by occurrence: mine added and removed, theirs kept', () => {
    expect(mergeViews(['2026-03-01', '2026-03-02'], ['2026-03-02', '2026-03-09'], ['2026-03-01', '2026-03-02', '2026-03-05']))
      .toEqual(['2026-03-02', '2026-03-05', '2026-03-09']);
  });
  it('keeps the other tab\'s fields and applies only what I changed', () => {
    const base = app({ notes: 'old' });
    const cur = { ...base, salary: '5k', updatedAt: 'x' };
    const out = applyEdits(cur, form(base, { notes: 'mine' }), base);
    expect([out.notes, out.salary]).toEqual(['mine', '5k']);
  });
  it('reports a clash only when both sides changed the same field to different values', () => {
    const base = app({ notes: 'old' });
    expect(clashes(form(base, { notes: 'mine' }), base, { ...base, notes: 'theirs' })).toEqual(['notes']);
    expect(clashes(form(base, { notes: 'same' }), base, { ...base, notes: 'same' })).toEqual([]);
    expect(clashes(form(base, { salary: '1' }), base, { ...base, notes: 'theirs' })).toEqual([]);
  });
  it('clearing the applied date in the form does not count as an edit', () => {
    const base = app({ status: 'assess', appliedAt: '2026-03-02' });
    expect(applyEdits(base, form(base, { appliedAt: '' }), base).appliedAt).toBe('2026-03-02');
  });
});

describe('small helpers', () => {
  it('groups locations into cities and guesses the work mode', () => {
    expect(regionOf('Boon Lay, West Region, Singapore')).toBe('新加坡');
    expect(regionOf('勿洛站 EW5')).toBe('新加坡');
    expect(regionOf('Johor Bahru')).toBe('新山');
    expect(regionOf('Some Town, Elsewhere')).toBe('Elsewhere');
    expect([guessMode('Remote (APAC)'), guessMode('KL, hybrid'), guessMode('KL')]).toEqual(['remote', 'hybrid', null]);
  });
  it('only contracts have a length', () => {
    expect(monthsOf(app({ jobType: 'contract', contractMonths: 6 }))).toBe(6);
    expect(monthsOf(app({ jobType: 'fulltime', contractMonths: 6 }))).toBeNull();
  });
});

describe('list sorting', () => {
  const rows = [
    app({ id: '1', company: '中文公司', createdAt: '2026-03-01T00:00:00Z' }),
    app({ id: '2', company: 'beta', createdAt: '2026-03-03T00:00:00Z' }),
    app({ id: '3', company: '', createdAt: '2026-03-02T00:00:00Z' }),
    app({ id: '4', company: 'Alpha', createdAt: '2026-03-04T00:00:00Z' }),
  ];
  const ids = (l: Application[]) => l.map(a => a.id).join();
  it('defaults to newest created first', () => {
    expect(ids(sortRows(rows, null, 1))).toBe('4,2,3,1');
  });
  it('puts English before Chinese, empties last in both directions', () => {
    const byName = (a: Application) => a.company || null;
    expect(ids(sortRows(rows, byName, 1))).toBe('4,2,1,3');
    expect(ids(sortRows(rows, byName, -1))).toBe('1,2,4,3');
  });
  it('cycles ascending → descending → default', () => {
    expect(nextSort(null, 'k')).toEqual({ k: 'k', dir: 1 });
    expect(nextSort({ k: 'k', dir: 1 }, 'k')).toEqual({ k: 'k', dir: -1 });
    expect(nextSort({ k: 'k', dir: -1 }, 'k')).toBeNull();
    expect(nextSort({ k: 'k', dir: -1 }, 'j')).toEqual({ k: 'j', dir: 1 });
  });
});
