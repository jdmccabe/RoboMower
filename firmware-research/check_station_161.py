"""Replay only the December 28 Main 112.3 incident. No device or service I/O."""
import json

from check_pull_timing import ROOT, VERSION, closed_logs, require


def timeline(logs):
    require(len(logs) == 7019 and all(a[0] <= b[0] and a[1] < b[1]
            for a, b in zip(logs, logs[1:])), 'Incomplete or reordered archive')
    rows = {i: (round(t*1000), m, int(n), v[1:]) for t,i,m,n,v in logs}
    leaving = 'PatternActivityLeavingHiReP.c'
    station = 'ChargingStation.c'

    def event(i, module, line, *values):
        t,m,n,v = rows[i]
        require((m,n) == (module,line) and v[:len(values)] == list(map(str,values)),
                f'Unexpected record {i}')
        return t

    def matches(first, last, module, line):
        return [i for i,(_,m,n,_) in rows.items() if first <= i <= last and (m,n)==(module,line)]

    event(74451, leaving, 993, 19, 8)
    event(74569, 'LoopSystem.c', 1511, 1, 0)
    event(74574, 'LoopSystem.c', 1511, 0, 1)
    event(74739, 'LoopSystem.c', 1511, 1, 0)
    require(not matches(74740, 75691, 'LoopSystem.c', 1511), 'Loop history changed')
    require(matches(74452,75032,leaving,993)==[75015], 'Other Leaving transitions')
    durations = []
    edges = {}
    for start,end,charging in [(74550,74608,74611),(74780,74825,74829),(75004,75032,75033)]:
        lost = event(start, 'ChargerProxy.c', 760)
        ready = event(end, 'ChargerProxy.c', 768)
        require(matches(start,end,'ChargerProxy.c',768)==[end], 'Unexpected ready edge')
        event(charging, 'SafetySupervisor.c', 2081, 0)
        first,second = matches(start,end,'ChargerProxy.c',490)
        power = event(first, 'ChargerProxy.c', 490, 1, 0)
        event(second, 'ChargerProxy.c', 490, 1, 0)
        unexpected = matches(start,end,leaving,1390)
        require(unexpected == ([75014] if start==75004 else []), 'Different charger report')
        durations.append(ready-lost)
        edges[start] = (lost, power, ready)

    lost, power, ready = edges[75004]
    trigger = event(75014, leaving, 1390, 8)
    change = event(75015, leaving, 993, 8, 2)
    require(lost <= trigger <= change < power < ready, 'Different transition timing')
    counts = matches(75015,75428,leaving,1477)
    require([int(rows[i][3][0]) for i in counts] == list(range(1,101)), 'Counter gap')
    event(75428, leaving, 1462, 101)
    event(75429, leaving, 993, 2, 0)
    event(75433, leaving, 2225, 5)
    fault = event(75455, 'MowerApp.c', 1436, 161)
    for begin,enable,end,expected in [(74305,74311,74325,[74312]),
                                      (75463,75479,75691,[75480,75550,75594,75672])]:
        event(begin, station, 1374, 0, 8)
        event(enable, station, 1374, 8, 7)
        event(end, station, 1374, 7, 0)
        requests = matches(enable,end,station,2230)
        require(requests==expected and all(rows[i][3]==['1'] for i in requests),
                'Loop command history differs')
        require(matches(enable,end,station,1964)==([75690] if begin==75463 else []),
                'Loop timeout history differs')
    event(75410, 'PositionFusion.c', 935, 1, 0)
    resumed = event(75677, 'PositionFusion.c', 935, 0, 1, 1)
    timeout = event(75690, station, 1964)
    require(matches(75411,75690,'PositionFusion.c',935)==[75677] and fault < resumed < timeout,
            'RTK filter history differs')
    return dict(proxy_unready_ms=durations, unexpected_after_unready_ms=trigger-lost,
                transition_before_power_fall_ms=power-change, loop_timeout_after_fault_ms=timeout-fault,
                filter_resumed_before_loop_timeout_ms=timeout-resumed)


def snapshots(captures):
    early,late = sorted(captures,key=lambda d:d['started'])
    for capture, count, fix in [(early,1,0),(late,4,2)]:
        require(capture['version']==VERSION and all(capture[k] is True for k in
                ('identity_verified','complete','closed')), 'Unverified native snapshot')
        queries = capture['queries']
        require({q.get('round',0) for q in queries} == set(range(count)), 'Unexpected rounds')
        for index in range(count):
            group = [q for q in queries if q.get('round',0)==index]

            def values(name, field):
                records = [q for q in group if q['name']==name]
                require(all(q['result']==0 for q in records), 'Failed getter '+name)
                items = [q['values'][field]['value'] for q in records]
                kind = int if field in ('errorCode','solution','signalQuality') else bool
                require(all(type(v) is kind for v in items), 'Invalid value for '+name)
                return items

            error = 'MowerApp.GetError'
            require(group[0]['name']==group[-1]['name']==error and
                    values(error,'errorCode')==[161,161], 'Unbracketed fault')
            require(values('GnssRtk.GetRtkSolution','solution')==[fix] and
                    values('LoopSystem.GetSignalQuality','signalQuality')==[0]*5 and
                    values('ChargingStation.GetCsConnected','connected')==[True]*(2 if capture is early else 1),
                    'Station or receiver evidence differs')
            if index==0:
                require(values('MowerApp.IsErrorConfirmable','confirmable')==[False] and
                        values('ChargingStation.GetMowerInCS','inChargingStation')==[False],
                        'Fault or dock status differs')
            expected = [False] if capture is late and index==0 else []
            for name,field in [('StopButton.IsActivated','isActivated'),
                               ('SafetySupervisor.GetWheelTwoSeparateActionsStatus','active'),
                               ('SafetySupervisor.GetBladeTwoSeparateActionsStatus','active')]:
                require(values(name,field)==expected, 'STOP or acknowledgement history differs')
    return dict(fixed_rounds_with_161=4, software_stop_observations=1, physical_stop=None)


if __name__ == '__main__':
    archive = ROOT/'private/restart-analysis-20261024'
    folders = {p.parent for p in archive.glob('**/LogMultiFile__debug_1075*.log.txt')
               if 107520 <= int(p.name.split('_')[-1].split('.')[0]) <= 107543}
    records = ROOT.parent/'app/private/diagnostics/station-161'
    print(json.dumps(dict(**timeline(closed_logs(folders)), **snapshots(
        [json.loads(p.read_bytes()) for p in records.glob('native-*.json')])),indent=2))
