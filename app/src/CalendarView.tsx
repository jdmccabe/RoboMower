import { CalendarDays, Leaf } from 'lucide-react'
import { calendarTasks, WEEKDAYS } from './calendar'
import type { Snapshot } from './types'

const format = (minutes: number) => `${String(Math.floor(minutes / 60) % 24).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`

export function CalendarView({ snapshot }: { snapshot: Snapshot }) {
  const tasks = calendarTasks(snapshot.calendar)
  return <section className="panel">
    <div className="panel-heading">
      <div><span className="eyebrow">WEEKLY VIEW</span>
        <h3>{snapshot.source === 'demo' ? 'An example mowing week' : 'Reported schedule'}</h3>
      </div><span className="badge">View only</span>
    </div>
    {tasks.length ? <div className="week-grid">
      {WEEKDAYS.map(day => {
        const windows = tasks.filter(task => task[day] === true)
        return <div className="day-column" key={day}>
          <span>{day.slice(0, 3)}</span>
          {windows.map((task, index) => {
            const area = snapshot.work_areas.find(area => area.workAreaId === task.workAreaId)
            return <div className="schedule-window" key={index}>
              <Leaf size={17}/><strong>{area?.name || 'Mowing window'}</strong>
              <small>{typeof task.start === 'number' && typeof task.duration === 'number'
                ? `${format(task.start)}–${format(task.start + task.duration)}${task.start+task.duration>1440?' (+1 day)':''}` : 'Time not reported'}</small>
            </div>
          })}
          {!windows.length && <small className="day-empty">No window</small>}
        </div>
      })}
    </div> : <div className="empty-state">
      <CalendarDays size={30}/><h3>No schedule returned</h3>
      <p>This observation did not include schedule windows.</p>
    </div>}
    <p className="small-note">Times use the mower’s local clock. An overnight window is labeled with its following-day end.</p>
  </section>
}
