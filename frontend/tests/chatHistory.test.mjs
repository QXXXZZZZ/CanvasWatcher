import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const code = ts.transpileModule(readFileSync(new URL('../src/chatHistory.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ESNext },
}).outputText;
const { formatConversationDate, parseConversationList } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));

test('conversation dates are relative when recent and short otherwise', () => {
  const now = new Date('2026-09-20T12:00:00Z');
  assert.equal(formatConversationDate(null, now), '');
  assert.equal(formatConversationDate('not a date', now), '');
  assert.equal(formatConversationDate('2026-09-20T11:59:30Z', now), 'Just now');
  assert.equal(formatConversationDate('2026-09-20T12:05:00Z', now), 'Just now');
  assert.equal(formatConversationDate('2026-09-20T11:15:00Z', now), '45 min ago');
  assert.equal(formatConversationDate('2026-09-20T07:00:00Z', now), '5 h ago');
  assert.equal(formatConversationDate('2026-09-17T12:00:00Z', now), '3 d ago');
  assert.match(formatConversationDate('2026-08-03T12:00:00Z', now), /^Aug \d{1,2}$/);
  assert.match(formatConversationDate('2025-08-03T12:00:00Z', now), /^Aug \d{1,2}, 2025$/);
});

test('conversation list parsing drops malformed rows and fills defaults', () => {
  assert.deepEqual(parseConversationList(null), []);
  assert.deepEqual(parseConversationList({ conversations: {} }), []);
  assert.deepEqual(parseConversationList({ conversations: [
    { id: 'a', title: 'Exam dates', updated_at: '2026-09-20T12:00:00+00:00', message_count: 4 },
    { id: 'b', title: '  ', updated_at: 5 },
    { title: 'missing id' },
    null,
  ] }), [
    { id: 'a', title: 'Exam dates', updated_at: '2026-09-20T12:00:00+00:00', message_count: 4 },
    { id: 'b', title: 'New chat', updated_at: null, message_count: 0 },
  ]);
});

test('drawer history view is accessible and refreshes after turns and deletes', () => {
  const drawer = readFileSync(new URL('../src/AIChatDrawer.tsx', import.meta.url), 'utf8');
  assert.match(drawer, /aria-pressed=\{view === "history"\}/);
  assert.match(drawer, /aria-current=\{current \? "true" : undefined\}/);
  assert.match(drawer, /No past chats yet\./);
  assert.match(drawer, /window\.confirm\(/);
  assert.match(drawer, /method: "DELETE"/);
  assert.match(drawer, /if \(row\.id === conversation\) reset\(\);/);
  assert.match(drawer, /finally \{\s*setBusy\(false\);\s*if \(historyLoaded\.current\) void refreshHistory\(\);/);
  assert.match(drawer, /localStorage\.setItem\(STORAGE_KEY, id\)/);
});
