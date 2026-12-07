# -*- coding: utf-8 -*-
"""
密码口径回归测试（2026-09 收口后）

统一口径：前端所有入口提交明文，后端统一 md5→make_password（存储
make_password(md5(明文))），登录在 login.py 内做 md5 归一。
登录同时兼容旧版前端（浏览器缓存）提交的 md5(明文)。

覆盖：
- 建用户（UserCreateSerializer）→ 明文登录 ✓ / 旧前端 md5 登录 ✓ / 错误密码计数
- 个人改密 change_password（明文 old/new）→ 新密码明文登录 ✓
- 管理员重置 reset_password（明文）→ 明文登录 ✓
- Excel 导入 UserProfileImportSerializer → 明文登录 ✓
"""
import hashlib

from django.test import TestCase
from rest_framework_simplejwt.tokens import RefreshToken

from dvadmin.system.models import Dept, Users
from dvadmin.system.views.user import UserCreateSerializer, UserProfileImportSerializer


def md5_hex(plain: str) -> str:
    return hashlib.md5(plain.encode('utf-8')).hexdigest()


class PasswordHashConsistencyTest(TestCase):
    USERNAME = 'hash_user'
    PLAIN = 'plain123abc'

    @classmethod
    def setUpTestData(cls):
        cls.dept = Dept.objects.create(name='散列测试部门', status=True)

    def _create_user(self, username=USERNAME, plain=PLAIN) -> Users:
        serializer = UserCreateSerializer(data={
            'username': username,
            'password': plain,  # 前端表单提交明文
            'name': '散列测试用户',
            'dept': self.dept.id,
        }, context={'request': None})
        serializer.is_valid(raise_exception=True)
        return serializer.save()

    def _login(self, username, password):
        # 浏览器必带 User-Agent；缺省会触发 save_login_log 的 KeyError（仅测试环境）
        return self.client.post('/api/login/', {'username': username, 'password': password},
                                content_type='application/json', HTTP_USER_AGENT='pytest/1.0')

    def _assert_login_ok(self, resp):
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['code'], 2000, resp.content)

    # ---- 建用户 ----

    def test_create_path_login_with_plaintext(self):
        self._create_user()
        self._assert_login_ok(self._login(self.USERNAME, self.PLAIN))

    def test_create_path_login_with_legacy_md5_submission(self):
        """旧版前端（缓存）提交的是 md5(明文)，兼容登录"""
        self._create_user()
        self._assert_login_ok(self._login(self.USERNAME, md5_hex(self.PLAIN)))

    def test_login_wrong_password_increments_error_count(self):
        user = self._create_user()
        resp = self._login(self.USERNAME, 'wrong-password')
        self.assertNotEqual(resp.json().get('code'), 2000)
        user.refresh_from_db()
        self.assertEqual(user.login_error_count, 1)

    # ---- 个人改密 ----

    def test_change_password_via_api(self):
        user = self._create_user()
        user.is_superuser = True
        user.save()
        token = str(RefreshToken.for_user(user).access_token)
        new_plain = 'newpass456xy'
        resp = self.client.put(
            '/api/system/user/change_password/',
            {'oldPassword': self.PLAIN, 'newPassword': new_plain, 'newPassword2': new_plain},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(resp.json().get('code'), 2000, resp.content)
        self._assert_login_ok(self._login(self.USERNAME, new_plain))

    # ---- 管理员重置（收口后前端提交明文） ----

    def test_reset_password_via_api_with_plaintext(self):
        user = self._create_user()
        superuser = Users.objects.create_user(
            username='hash_admin', password='admin123456xyz', name='管理员', is_superuser=True,
        )
        token = str(RefreshToken.for_user(superuser).access_token)
        new_plain = 'reset789pwd'
        resp = self.client.put(
            f'/api/system/user/{user.id}/reset_password/',
            {'newPassword': new_plain, 'newPassword2': new_plain},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(resp.json().get('code'), 2000, resp.content)
        self._assert_login_ok(self._login(self.USERNAME, new_plain))

    # ---- Excel 导入 ----

    def test_import_path_loginable(self):
        serializer = UserProfileImportSerializer(data={
            'username': 'import_user',
            'name': '导入用户',
            'password': self.PLAIN,
        }, context={'request': None})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        self._assert_login_ok(self._login('import_user', self.PLAIN))
