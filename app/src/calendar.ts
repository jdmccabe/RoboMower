export type CalendarTask = Record<string, number | boolean | undefined>
export const WEEKDAYS=['monday','tuesday','wednesday','thursday','friday','saturday','sunday'] as const
export type Weekday = typeof WEEKDAYS[number]
export type CalendarWindow = {start:number;duration:number;workAreaId?:number}&Record<Weekday,boolean>

export function calendarTasks(value: unknown): CalendarTask[] {
  // The cloud Calendar is {tasks: [...]}; early sample data used a bare array.
  const rows = Array.isArray(value) ? value
    : value !== null && typeof value === 'object' && 'tasks' in value && Array.isArray(value.tasks)
      ? value.tasks : []
  return rows.filter(row => row !== null && typeof row === 'object' && !Array.isArray(row)) as CalendarTask[]
}
