-- ==========================================================================
-- 예측판 (YECHEUKPAN) — 문의 접수 (/contact.html)
-- Supabase SQL Editor에서 한 번 실행합니다. (재실행해도 안전)
--
-- · yp_contacts       : 문의 저장소. 공개 키(anon)로는 읽기·쓰기 모두 불가.
--                       확인은 Supabase 대시보드 Table Editor 또는 SQL Editor.
-- · yp_add_contact()  : 유일한 쓰기 경로(SECURITY DEFINER). 검증·금칙어·
--                       도배 방지(같은 브라우저 1분 1건 / 하루 5건) 후 insert.
-- ==========================================================================

create extension if not exists pgcrypto with schema extensions;

-- ---------- 1. 테이블 ----------
create table if not exists public.yp_contacts (
  id         bigserial primary key,
  name       text not null,
  email      text not null,
  contact    text,                                    -- 회신 연락처(전화·SNS 등, 선택)
  kind       text not null default 'etc'
             check (kind in ('data','partner','privacy','bug','etc')),
  body       text not null,
  status     text not null default 'new'
             check (status in ('new','read','done')),
  client_id  text,                                    -- 브라우저 식별값(도배 방지용)
  page_url   text,                                    -- 문의를 남긴 페이지
  user_agent text,
  created_at timestamptz not null default now()
);
create index if not exists yp_contacts_created_idx on public.yp_contacts (created_at desc);
create index if not exists yp_contacts_client_idx  on public.yp_contacts (client_id, created_at desc);

-- ---------- 2. 접근 제어 ----------
alter table public.yp_contacts enable row level security;
revoke all on public.yp_contacts from anon, authenticated;
-- select 정책을 만들지 않는다 → 공개 키로는 어떤 문의도 읽을 수 없다.
-- (운영자 확인은 대시보드 = service_role)

-- ---------- 3. 문의 접수 RPC ----------
create or replace function public.yp_add_contact(
  p_name    text,
  p_email   text,
  p_kind    text,
  p_body    text,
  p_contact text default null,
  p_client  text default null,
  p_page    text default null
)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  v_id      bigint;
  v_at      timestamptz;
  v_name    text;
  v_email   text;
  v_contact text;
  v_kind    text;
  v_body    text;
  v_client  text;
  v_last    timestamptz;
  v_day     int;
  v_ua      text;
begin
  -- 문의 유형
  v_kind := coalesce(nullif(btrim(p_kind), ''), 'etc');
  if v_kind not in ('data','partner','privacy','bug','etc') then
    raise exception 'bad_kind';
  end if;

  -- 이름/닉네임
  v_name := btrim(regexp_replace(coalesce(p_name, ''), '\s+', ' ', 'g'));
  if char_length(v_name) < 1 then raise exception 'name_required'; end if;
  if char_length(v_name) > 30 then raise exception 'name_too_long'; end if;

  -- 회신 이메일
  v_email := btrim(coalesce(p_email, ''));
  if v_email !~ '^[^@[:space:]]{1,64}@[^@[:space:]]{1,190}\.[A-Za-z]{2,}$' then
    raise exception 'bad_email';
  end if;

  -- 회신 연락처(선택)
  v_contact := nullif(btrim(coalesce(p_contact, '')), '');
  if v_contact is not null and char_length(v_contact) > 40 then
    raise exception 'contact_too_long';
  end if;

  -- 내용
  v_body := btrim(regexp_replace(coalesce(p_body, ''), '[ \t]+', ' ', 'g'));
  v_body := regexp_replace(v_body, '\n{3,}', E'\n\n', 'g');
  if char_length(v_body) < 5 then raise exception 'body_required'; end if;
  if char_length(v_body) > 2000 then raise exception 'body_too_long'; end if;
  if public.yp_banned(v_name || ' ' || v_body) then raise exception 'banned'; end if;

  v_client := nullif(btrim(coalesce(p_client, '')), '');
  if v_client is not null and char_length(v_client) < 6 then v_client := null; end if;

  -- 도배 방지
  if v_client is not null then
    select max(created_at) into v_last
      from public.yp_contacts where client_id = v_client;
    if v_last is not null and v_last > now() - interval '60 seconds' then
      raise exception 'cooldown';
    end if;
    select count(*) into v_day
      from public.yp_contacts
     where client_id = v_client and created_at > now() - interval '1 day';
    if v_day >= 5 then raise exception 'rate_limited'; end if;
  end if;

  v_ua := left(coalesce(nullif(current_setting('request.headers', true), '')::jsonb ->> 'user-agent', ''), 300);

  insert into public.yp_contacts (name, email, contact, kind, body, client_id, page_url, user_agent)
  values (v_name, v_email, v_contact, v_kind, v_body, v_client,
          left(nullif(btrim(coalesce(p_page, '')), ''), 300),
          nullif(v_ua, ''))
  returning id, created_at into v_id, v_at;

  return jsonb_build_object(
    'ok', true,
    'id', v_id,
    'receipt', 'YP-' || to_char(v_at at time zone 'Asia/Seoul', 'YYMMDD') || '-' || lpad(v_id::text, 4, '0'),
    'received_at', v_at
  );
end $$;

-- ---------- 4. 실행 권한 ----------
grant execute on function public.yp_add_contact(text, text, text, text, text, text, text)
  to anon, authenticated;
revoke execute on function public.yp_add_contact(text, text, text, text, text, text, text)
  from public;

-- 확인용(대시보드에서 실행):
--   select id, kind, status, name, email, contact, left(body, 60) as body,
--          to_char(created_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as at
--     from public.yp_contacts order by id desc limit 20;
