"""
Tests that the installed edx-bulk-grades views require gradebook access.
"""

import importlib.util
import unittest
from unittest.mock import patch

import ddt
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from common.djangoapps.student.roles import (
    CourseDataResearcherRole,
    CourseInstructorRole,
    CourseLimitedStaffRole,
    CourseStaffRole,
    OrgInstructorRole,
    OrgStaffRole,
)
from common.djangoapps.student.tests.factories import UserFactory
from xmodule.modulestore.tests.django_utils import SharedModuleStoreTestCase
from xmodule.modulestore.tests.factories import CourseFactory

PASSWORD = 'Password1234'

ENDPOINTS = (
    ('bulk_grades:bulk_grades', 'get'),
    ('bulk_grades:bulk_grades', 'post'),
    ('bulk_grades:bulk_grades.history', 'get'),
    ('bulk_grades:interventions', 'get'),
)

REFUSED = (
    'anonymous',
    'no_role',
    'other_course_staff',
    'other_org_staff',
    'data_researcher',
    'inactive_course_staff',
)

ALLOWED = (
    'course_staff',
    'course_instructor',
    'limited_staff',
    'org_staff',
    'org_instructor',
    'global_staff',
)

PLUGIN_REFUSED = ('other_org_global_course_creator',)

PLUGIN_ALLOWED = ('org_global_course_creator',)


class BulkGradesPermissionsBase(SharedModuleStoreTestCase):
    """
    Shared setup and request helpers for the bulk grades permission tests.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.course = CourseFactory.create(org='tenanta', course='bulk', run='2026')
        cls.other_course = CourseFactory.create(org='tenanta', course='other', run='2026')

    def _login_as(self, caller):
        """
        Log the test client in as the given kind of caller.
        """
        if caller == 'anonymous':
            return
        user = UserFactory(
            password=PASSWORD,
            is_staff=caller == 'global_staff',
        )
        roles = self._roles()
        if caller in roles:
            roles[caller].add_users(user)
        self.client.login(username=user.username, password=PASSWORD)
        if caller == 'inactive_course_staff':
            user.is_active = False
            user.save()

    def _roles(self):
        """
        Map each kind of caller to the role it holds.
        """
        return {
            'other_course_staff': CourseStaffRole(self.other_course.id),
            'other_org_staff': OrgStaffRole('tenantb'),
            'data_researcher': CourseDataResearcherRole(self.course.id),
            'inactive_course_staff': CourseStaffRole(self.course.id),
            'course_staff': CourseStaffRole(self.course.id),
            'course_instructor': CourseInstructorRole(self.course.id),
            'limited_staff': CourseLimitedStaffRole(self.course.id),
            'org_staff': OrgStaffRole(self.course.org),
            'org_instructor': OrgInstructorRole(self.course.org),
        }

    def _request(self, url_name, method, course_id=None):
        """
        Call one bulk grades endpoint.
        """
        url = reverse(url_name, kwargs={'course_id': course_id or str(self.course.id)})
        data = None
        if method == 'post':
            data = {'csv': SimpleUploadedFile('grades.csv', b'user_id,course_id\n', content_type='text/csv')}
        return getattr(self.client, method)(url, data)


@ddt.ddt
class BulkGradesPermissionsTest(BulkGradesPermissionsBase):
    """
    Cover every bulk grades route and method for each kind of caller.
    """

    @ddt.data(*[(caller, *endpoint) for caller in REFUSED for endpoint in ENDPOINTS])
    @ddt.unpack
    def test_refused(self, caller, url_name, method):
        self._login_as(caller)
        with patch('bulk_grades.api.GradeCSVProcessor.process_file') as process_file:
            response = self._request(url_name, method)
        assert response.status_code == 403
        process_file.assert_not_called()

    @ddt.data(*[(caller, *endpoint) for caller in ALLOWED for endpoint in ENDPOINTS])
    @ddt.unpack
    def test_allowed(self, caller, url_name, method):
        self._login_as(caller)
        assert self._request(url_name, method).status_code == 200

    @ddt.data(*ENDPOINTS)
    @ddt.unpack
    def test_unknown_course_is_refused(self, url_name, method):
        self._login_as('course_staff')
        assert self._request(url_name, method, 'course-v1:tenanta+missing+2026').status_code == 403

    @ddt.data(*ENDPOINTS)
    @ddt.unpack
    def test_invalid_course_key_is_not_found(self, url_name, method):
        self._login_as('global_staff')
        assert self._request(url_name, method, 'bad+course+key').status_code == 404


@unittest.skipUnless(
    importlib.util.find_spec('edly_features_app') is not None,
    'edly_features_app is not installed',
)
@ddt.ddt
class BulkGradesGlobalCourseCreatorPermissionsTest(BulkGradesPermissionsBase):
    """
    Cover the callers that hold the Edly GlobalCourseCreatorRole.
    """

    def _roles(self):
        from edly_features_app.roles import GlobalCourseCreatorRole

        return {
            'other_org_global_course_creator': GlobalCourseCreatorRole('tenantb'),
            'org_global_course_creator': GlobalCourseCreatorRole(self.course.org),
        }

    @ddt.data(*[(caller, *endpoint) for caller in PLUGIN_REFUSED for endpoint in ENDPOINTS])
    @ddt.unpack
    def test_refused(self, caller, url_name, method):
        self._login_as(caller)
        with patch('bulk_grades.api.GradeCSVProcessor.process_file') as process_file:
            response = self._request(url_name, method)
        assert response.status_code == 403
        process_file.assert_not_called()

    @ddt.data(*[(caller, *endpoint) for caller in PLUGIN_ALLOWED for endpoint in ENDPOINTS])
    @ddt.unpack
    def test_allowed(self, caller, url_name, method):
        self._login_as(caller)
        assert self._request(url_name, method).status_code == 200
