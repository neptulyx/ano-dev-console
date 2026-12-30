"""Route calibration page requests through the existing IPC job link."""
from .executor_link import PENDING_STATES, ROBOT_OWNER
from .ipc_protocol import DEVICE_ACTIONS
from .site_profile import section

TOOL_KIND = {'/api/mcu': 'robot_mcu', '/api/tool-power': 'robot_tool_power'}


class GatewayAdapter:
    def __init__(self, link, offline):
        self.link = link
        self.offline = offline

    def motion(self, path, body=None):
        if path == '/api/status':
            return self.status()
        if path.startswith('/api/jobs/'):
            ident = path.removeprefix('/api/jobs/')
            if ident not in self.offline.owner.jobs:
                return self.link.robot_job('status', {'job_id': ident})
        if path == '/api/teacher-state' and body['job_id'] not in self.offline.owner.jobs:
            return self.teacher_state(body['job_id'])
        if path in TOOL_KIND:
            kind = TOOL_KIND[path]
            return (self.link.tool_capability(kind) if body is None else
                    self.link.robot_job('submit', body, job_type=kind))
        if path == '/api/manual-pick-place' and body is None:
            state = self.link.status()
            result = self.offline.motion(path)
            enabled = self.available(state, 'robot_pick_place') and self.pick_version(state) is not None
            if enabled:
                return dict(result, hardware_available=True, detail='The IPC checks the reviewed reference and path.')
            return result
        if path in ('/api/answer', '/api/manual-control', '/api/teacher-control'):
            if body.get('job_id') not in self.offline.owner.jobs:
                if path == '/api/teacher-control' and body.get('action') == 'heartbeat':
                    return self.link.robot_job('heartbeat', body)
                if path != '/api/answer' and body.get('action') != 'confirm':
                    raise ValueError('Check the original IPC job before you send another request.')
                kind = 'robot_calibration' if path == '/api/answer' else 'robot_step'
                return self.link.robot_job('reply', body, job_type=kind)
        if body is not None:
            action = body.get('action')
            if path == '/api/calibration' and action in DEVICE_ACTIONS:
                return self.link.robot_job('submit', body, job_type='robot_calibration')
            if path == '/api/teaching' and action != 'simulate':
                return self.link.robot_job('submit', body, job_type='robot_teaching')
            if path == '/api/manual-pick-place':
                if action == 'REPEAT':
                    raise ValueError('Managed REPEAT is disabled.')
                if action in ('PICK', 'PLACE'):
                    if 'project' in body:
                        profile = section(self.offline.owner.root, 'manual_pick_place')
                        reference = profile.get(action.lower())
                        if (not isinstance(reference, dict)
                                or type(body.get('reference_version')) is not int
                                or body['reference_version'] != profile.get('reference_version')
                                or body.get('station') != profile.get('station')
                                or any(body.get(field) != reference.get(field)
                                       for field in ('project', 'calibration', 'manifest', 'pick_tag', 'place_tag'))):
                            raise ValueError('Select the reviewed Pick/place reference for this station.')
                    return self.link.robot_job('submit', body, job_type='robot_pick_place')
        return self.offline.motion(path, body)

    def capture(self, path, body):
        return self.motion(path, body)

    def stop(self, path, body):
        lost = path == '/api/teacher-control' and body.get('supervision_lost') is True
        report = self.link.stop(body, trigger_code='dev_teaching_lost') if lost else self.link.stop(body)
        if body.get('job_id') in self.offline.owner.jobs:
            self.offline.stop(path, body)
        if report.get('received') is not True:
            raise OSError('Stop is unconfirmed. Use the physical e-stop if necessary.')
        return dict(stop_requested=True, stop_unconfirmed=not report['confirmed'])

    @staticmethod
    def available(state, kind):
        return bool(state['robot_step_available'] and state.get('armed_for') == ROBOT_OWNER
                    and not state.get('stop_unconfirmed')
                    and state['executor_health']['job_types'].get(kind) == 1)

    def pick_version(self, state):
        profile = section(self.offline.owner.root, 'manual_pick_place')
        station = (state.get('module_attestation') or {}).get('station')
        version = profile.get('reference_version')
        if (type(station) is int and station == profile.get('station')
                and type(version) is int and version > 0
                and all(isinstance(profile.get(name), dict) for name in ('pick', 'place'))):
            return version
        return None

    def teacher_state(self, ident):
        snapshot = self.link.robot_job_snapshot(ident)
        job = snapshot['job']
        state = self.link.status()
        report = job['result']
        station = (snapshot.get('module_attestation') or {}).get('station')
        lease = self.link.robot_lease or {}
        motion_available = bool(
            self.available(state, 'robot_teaching') and snapshot.get('armed') is True
            and snapshot.get('armed_for') == ROBOT_OWNER and type(station) is int
            and snapshot.get('lease_valid') is True and snapshot.get('latest_job_id') == ident
            and snapshot.get('active_job_id') is None and job['state'] == 'done'
            and job.get('outcome') == 'succeeded' and not report.get('execution_uncertain')
            and snapshot.get('boot') == state.get('executor_boot')
            and snapshot.get('stop_generation') == state.get('stop_generation')
            and station == (state.get('module_attestation') or {}).get('station'))
        project = report.get('project') or {}
        binding = (job.get('checkpoint') or {}).get('station_binding') or {}
        alignment = None
        # A saved validation result must still belong to the current IPC hold.
        if (motion_available and report.get('teaching_action') == 'validate_move' and isinstance(project, dict)
                and lease.get('lease_id') and binding.get('source') == 'ipc_station_hold'
                and binding.get('boot') == lease.get('boot') == snapshot['boot']
                and binding.get('lease_id') == lease['lease_id'] and binding.get('station') == station
                and binding.get('stop_generation') == snapshot['stop_generation']):
            validation = project.get('validation') or {}
            if (validation.get('status') == 'completed' and validation.get('validation_mode') == 'fixed_z'
                    and not validation.get('execution_uncertain')
                    and all((validation.get('id'), validation.get('grasp_sha256'), project.get('project')))):
                alignment = dict(job_id=ident, capture_id=validation['id'],
                                 grasp_sha256=validation['grasp_sha256'], project=project['project'])
        return dict(report, motion_available=motion_available, descent_alignment=alignment)

    def status(self):
        result = self.offline.motion('/api/status')
        state = self.link.status()
        has_calibration = self.available(state, 'robot_calibration')
        has_teaching = self.available(state, 'robot_teaching')
        pick_version = self.pick_version(state) if self.available(state, 'robot_pick_place') else None
        result.update(allow_camera=has_calibration, allow_manual=has_calibration,
                      allow_auto_calibration=has_calibration, allow_teaching=has_teaching,
                      allow_teacher_motion=has_teaching,
                      allow_manual_pick_place=pick_version is not None)
        if any((has_calibration, has_teaching, result['allow_manual_pick_place'])):
            result['gateway_review'] = {key: state.get(key) for key in
                                        ('executor_boot', 'executor_session', 'module_lease_id', 'stop_generation')}
            result['gateway_review']['station'] = (state.get('module_attestation') or {}).get('station')
            if pick_version is not None:
                result['gateway_review']['reference_version'] = pick_version
        job = state.get('executor_job') or {}
        if job.get('client_name') == ROBOT_OWNER and job.get('state') in PENDING_STATES:
            evidence = job['result']
            kind = ('calibration' if 'calibration_action' in evidence else
                    'teacher' if 'teaching_action' in evidence and evidence['teaching_action'] != 'vertical_descent'
                    else 'manual')
            owner = result['owner']
            ident = job['job_id']
            module = {'teacher': 'teaching', 'manual': 'manual-pick-place'}.get(kind, kind)
            owner['jobs'].append(dict(id=ident, state=job['state'], module=module,
                                      calibration_action=evidence.get('calibration_action')))
            owner['stop_targets'].append(dict(kind=kind, job_id=ident))
            owner['active'] = ident
        return result
