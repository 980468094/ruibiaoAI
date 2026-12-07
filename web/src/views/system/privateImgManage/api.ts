import { request } from '/@/utils/service';
import { UserPageQuery, AddReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = '/api/gallery/galleries/';
export const apiPrefix1 = 'api/gallery/images/';

export function GetList(query: UserPageQuery) {
  return request({
    url: apiPrefix,
    method: 'get',
    params: query,
  });
}
export function GetListImg(query: UserPageQuery, config?: any) {
  return request({
    url: apiPrefix1,
    method: 'get',
    params: query,
    ...config,
  });
}
export function addImg(obj: AddReq) {
  return request({
    url: apiPrefix1,
    method: 'post',
    data: obj,
  });
}

export function GetObj(id: InfoReq) {
  return request({
    url: apiPrefix1 + id + '/',
    method: 'get',
  });
}

export function AddObj(obj: AddReq) {
  return request({
    url: apiPrefix,
    method: 'post',
    data: obj,
  });
}

export function UpdateObj(obj: EditReq) {
  return request({
    url: apiPrefix + obj.id + '/',
    method: 'put',
    data: obj,
  });
}
export function UpdateObjImg(id: any,obj: EditReq) {
  return request({
    url: apiPrefix1 + id + '/',
    method: 'put',
    data: obj,
  });
}

export function DelObj(id: string | number) {
  return request({
    url: apiPrefix + id + '/',
    method: 'delete',
  });
}
export function DelObjImg(id: string | number) {
  return request({
    url: apiPrefix1 + id + '/',
    method: 'delete',
  });
}
