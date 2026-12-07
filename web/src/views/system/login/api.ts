import { request } from "/@/utils/service";

export function getCaptcha() {
    return request({
        url: '/api/captcha/',
        method: 'get',
    });
}
export function login(params: object) {
    return request({
        url: '/api/login/',
        method: 'post',
        data: params
    });
}

/** 短信登录开关（控制登录页手机号页签展示） */
export function getSmsConfig() {
    return request({
        url: '/api/auth/sms/config/',
        method: 'get',
        headers: { isToken: false },
    });
}

/** 发送短信验证码 */
export function sendSmsCode(params: object) {
    return request({
        url: '/api/auth/sms/send/',
        method: 'post',
        data: params,
        headers: { isToken: false },
    });
}

/** 手机号验证码登录（手机号不存在时自动注册） */
export function smsLogin(params: object) {
    return request({
        url: '/api/auth/sms/login/',
        method: 'post',
        data: params,
        headers: { isToken: false },
    });
}
