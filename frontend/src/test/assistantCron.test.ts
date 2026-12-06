import { describe, expect, it } from 'vitest';

import { buildCron, describeCron, parseCron } from '../components/assistant/AssistantTasksPanel';

describe('assistant schedule helpers', () => {
  it('builds cron from the repeat picker (weekdays count from Monday = 0)', () => {
    expect(buildCron('daily', '08:05', [], '')).toBe('5 8 * * *');
    expect(buildCron('weekdays', '07:30', [], '')).toBe('30 7 * * 0-4');
    expect(buildCron('weekends', '09:00', [], '')).toBe('0 9 * * 5,6');
    expect(buildCron('days', '20:00', [3, 1], '')).toBe('0 20 * * 1,3');
    expect(buildCron('hourly', '00:15', [], '')).toBe('15 * * * *');
    expect(buildCron('custom', '', [], ' 0 */2 * * * ')).toBe('0 */2 * * *');
  });

  it('describes common shapes and falls back to the raw expression', () => {
    expect(describeCron('30 7 * * 0-4')).toMatch(/^Weekdays at 7:30/);
    expect(describeCron('0 8 * * *')).toMatch(/^Every day at 8:00/);
    expect(describeCron('0 20 * * 1,3')).toMatch(/^Tue, Thu at /);
    expect(describeCron('15 * * * *')).toBe('Every hour at :15');
    expect(describeCron('0 */2 * * *')).toBe('Every 2 hours at :00');
    expect(describeCron('0 9 1 * *')).toMatch(/^Monthly on day 1 at /);
    expect(describeCron('*/5 1-3 * * *')).toBe('*/5 1-3 * * *');
  });

  it('reads a stored cron back into the picker (round trip)', () => {
    for (const cron of ['5 8 * * *', '30 7 * * 0-4', '0 9 * * 5,6', '0 20 * * 1,3', '15 * * * *']) {
      const { repeat, time, days } = parseCron(cron);
      expect(repeat).not.toBe('custom');
      expect(buildCron(repeat, time, days, '')).toBe(cron);
    }
    expect(parseCron('0 */2 * * *').repeat).toBe('custom');
    expect(parseCron('0 9 1 * *').repeat).toBe('custom');
  });
});
