# -*- coding: utf-8 -*-
"""
InitSettingsViewSet 匿名敏感配置过滤回归测试

背景（2026-09 P0 安全修复）：/api/init/settings/ 免认证返回全部系统配置，
其中 base.default_password 与 reset_to_default_password 组合构成账号接管链。
现要求：匿名请求（登录页初始化）剔除敏感键；带有效 JWT 的请求返回全量
（部门管理页用户表单依赖 base.default_password 预填新用户密码）。
"""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework_simplejwt.tokens import RefreshToken

from dvadmin.system.models import SystemConfig

Users = get_user_model()


class InitSettingsAnonymousFilteringTest(TestCase):
    def setUp(self):
        self.parent = SystemConfig.objects.create(
            key='base', title='基础配置', form_item_type=0, status=True,
        )
        SystemConfig.objects.create(
            parent=self.parent, key='default_password', title='默认密码',
            value='secret-default-pwd', form_item_type=1, status=True,
        )
        SystemConfig.objects.create(
            parent=self.parent, key='web_title', title='系统标题',
            value='睿标AI', form_item_type=1, status=True,
        )

    def _get_data(self, **headers):
        resp = self.client.get('/api/init/settings/', **headers)
        self.assertEqual(resp.status_code, 200)
        return json.loads(resp.content)['data']

    def test_anonymous_default_password_hidden(self):
        data = self._get_data()
        self.assertNotIn('base.default_password', data)
        self.assertNotIn('secret-default-pwd', resp_content(self.client))

    def test_anonymous_non_sensitive_still_returned(self):
        data = self._get_data()
        self.assertIn('base.web_title', data)

    def test_authenticated_user_gets_full_config(self):
        user = Users.objects.create_user(username='cfg_user', password='pwd123456789', name='配置用户')
        token = str(RefreshToken.for_user(user).access_token)
        data = self._get_data(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertIn('base.default_password', data)
        self.assertEqual(data['base.default_password'], 'secret-default-pwd')

    def test_invalid_token_treated_as_anonymous(self):
        """过期/非法 token 不应导致 401（登录页兜底），按匿名过滤处理"""
        data = self._get_data(HTTP_AUTHORIZATION='Bearer invalid-token-value')
        self.assertEqual(resp_status(self.client), 200)
        self.assertNotIn('base.default_password', data)


def resp_content(client):
    return client.get('/api/init/settings/').content.decode('utf-8')


def resp_status(client):
    return client.get('/api/init/settings/').status_code
