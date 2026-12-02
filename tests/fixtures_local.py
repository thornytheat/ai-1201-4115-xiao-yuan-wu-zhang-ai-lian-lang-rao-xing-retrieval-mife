from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from stepfree_paths.contracts import AccessSegmentReader, MobilityRouteNeed
from stepfree_paths.portal import AccessSegmentDesk
from stepfree_paths.waypoint_intake.service import parse_leg_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = AccessSegmentDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.leg_as_of = self.request['at']
        self.reader = AccessSegmentReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.leg_edition = self.portal.leg_registry.leg_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def leg_request_body(self, **leg_changes):
        original = dict(self.request)
        for external, internal in (('query', 'leg_query_value'), ('at', 'leg_as_of'), ('revision', 'leg_edition_id')):
            if internal in leg_changes:
                leg_changes[external] = leg_changes.pop(internal)
        if 'options' in leg_changes:
            leg_changes['options'] = original['options'] | leg_changes['options']
        return original | leg_changes

    def parse_leg_query(self, **leg_changes):
        return parse_leg_query(MobilityRouteNeed.from_body(self.leg_request_body(**leg_changes), self.reader), self.leg_edition.leg_rules)

    def perform(self, **leg_changes):
        return self.portal.search(self.leg_request_body(**leg_changes), self.reader)

    def amend_leg(self, leg_edition_id=1, **leg_changes):
        if 'leg_rules' in leg_changes:
            leg_changes['settings'] = leg_changes.pop('leg_rules')
        return self.portal.leg_registry.publish({'base': leg_edition_id, 'operation_id': f'change-{leg_edition_id}'} | leg_changes)

    def leg_record(self, leg_position=0):
        key = self.sample['initial']['upsert'][leg_position]['id']
        return next(access_segment for access_segment in self.leg_edition.access_segment_records if access_segment['id'] == key)
