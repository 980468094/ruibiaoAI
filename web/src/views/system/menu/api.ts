import { request } from '/@/utils/service';
import { UserPageQuery, AddReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = '/api/system/menu/';

export function GetList(query: UserPageQuery) {
  return request({
    url: apiPrefix,
    method: 'get',
    params: query,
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

export function DelObj(id: string | number) {
  return request({
    url: apiPrefix + id + '/',
    method: 'delete',
  });
}

export function lazyLoadMenu(query: UserPageQuery) {
  return request({
    url: apiPrefix,
    method: 'get',
    params: query,
  });
}

export function menuMoveUp(obj: AddReq) {
  return request({
    url: apiPrefix + 'move_up/',
    method: 'post',
    data: obj,
  });
}

export function menuMoveDown(obj: AddReq) {
  return request({
    url: apiPrefix + 'move_down/',
    method: 'post',
    data: obj,
  });
}
