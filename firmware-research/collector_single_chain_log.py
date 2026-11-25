"""Verify the native log for the exact owned, stationary single-chain profile."""
import decode_collector_capture as decoder
import prepare_collector_channel8 as profile


def verify(raw, samples):
    document, _ = decoder.gzip_document(raw)
    require = decoder.require
    require(isinstance(document, dict) and set(document) == {'swPkgVersion', 'cfgPkgVersion', 'nodes', 'recordings'},
            'Unknown single-chain log envelope')
    nodes = document['nodes']
    require(isinstance(nodes, list) and len(nodes) == 1 and isinstance(nodes[0], dict)
            and set(nodes[0]) == {'ni', 'name', 'type', 'swVersionString'}, 'Expected one native log node')
    node = nodes[0]
    require(decoder.uint(node['ni']) and (node['name'], node['type'], node['swVersionString'])
            == ('Main', 40, decoder.VERSION), 'Single-chain log node identity differs')
    rows = document['recordings']
    require(isinstance(rows, list) and len(rows) == samples and samples >= 2, 'Owned log sample count differs')

    model = decoder.model()
    methods = decoder.method_index(model)
    types = {entry['name']: entry for entry in model['types']}
    expected = {(operation[0] << 16) | operation[1]: (operation, width)
                for _, operation, _, width in profile.READS}
    times = []
    for row in rows:
        # Channel 8's sequenceCounterId is zero. Its native writer omits sc.
        require(isinstance(row, dict) and set(row) == {'st', 'ms', 'rsp'}
                and decoder.uint(row['st']) and decoder.uint(row['ms']), 'Unexpected single-chain clock fields')
        responses = row['rsp']
        require(isinstance(responses, list) and len(responses) == 1 and isinstance(responses[0], dict)
                and set(responses[0]) == {'ni', 'a'} and responses[0]['ni'] == node['ni'], 'Unexpected response node')
        groups = responses[0]['a']
        require(isinstance(groups, dict) and set(groups) == {'s'}, 'Unexpected response group')
        reads = groups['s']
        require(isinstance(reads, dict) and set(reads) == set(expected), 'Sample lacks the exact eight reads')
        for command_id, (operation, width) in expected.items():
            value = reads[command_id]
            require(isinstance(value, bytes) and len(value) == width, 'Native sensor response width differs')
            method, = methods[operation]
            fields = decoder.response_fields(method, value, types)
            if operation == (4586, 2):
                require(fields['mowerState']['raw'] == 2, 'A sample reports the mower outside Stopped')
        times.append(row['ms'])
    intervals = [end - start for start, end in zip(times, times[1:])]
    require(all(step > 0 for step in intervals), 'Non-increasing single-chain sample clock')
    return dict(samples=len(rows), responses_per_sample=len(expected), stopped_samples=len(rows),
                raw_ms_span=times[-1] - times[0], minimum_raw_ms_step=min(intervals),
                maximum_raw_ms_step=max(intervals), native_sequence_counter_present=False, sha256=decoder.sha(raw))
