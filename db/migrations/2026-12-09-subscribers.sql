-- ==========================================================================
-- 예측판 (YECHEUKPAN) — 아침·저녁 확률 브리핑 구독 (사이트 상단 입력 바)
-- Supabase SQL Editor에서 한 번 실행합니다. (재실행해도 안전)
--
-- · yp_subscribers       : 구독자 저장소. 공개 키(anon)로는 읽기·쓰기 모두 불가.
--                          확인은 Supabase 대시보드 Table Editor 또는 SQL Editor.
-- · yp_add_subscriber()  : 유일한 쓰기 경로(SECURITY DEFINER). 이메일 검증·
--                          중복 가입 1건 유지·도배 방지(같은 브라우저 1분 1건 /
--                          하루 8건) 후 insert. 허니팟 필드로 봇 차단.
-- ==========================================================================

create extension if not exists pgcrypto with schema extensions;

-- ---------- 1. 테이블 ----------
create table if not exists public.yp_subscribers (
  id          bigserial primary key,
  email       text not null,
  status      text not null default 'active'
              check (status in ('active','unsubscribed','bounced')),
  source      text,                                   -- 유입 위치(home·article·weekly 등)
  page_url    text,                                   -- 가입한 페이지 경로
  client_id   text,                                   -- 브라우저 식별값(도배 방지용)
  user_agent  text,
  unsub_token uuid not null default gen_random_uuid(),-- 향후 수신거부 링크용
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create unique index if not exists yp_subscribers_email_uidx
  on public.yp_subscribers (lower(email));
create index if not exists yp_subscribers_client_idx
  on public.yp_subscribers (client_id, created_at desc);
create index if not exists yp_subscribers_created_idx
  on public.yp_subscribers (created_at desc);

-- ---------- 2. 접근 제어 ----------
alter table public.yp_subscribers enable row level security;
revoke all on public.yp_subscribers from anon, authenticated;
-- select 정책을 만들지 않는다 → 공개 키로는 어떤 구독자도 읽을 수 없다.
-- (운영자 확인은 대시보드 = service_role)

-- ---------- 3. 구독 접수 RPC ----------
create or replace function public.yp_add_subscriber(
  p_email   text,
  p_source  text default 'home',
  p_client  text default null,
  p_page    text default null,
  p_website text default null          -- 허니팟(사람은 비워 둠)
)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  v_email  text;
  v_source text;
  v_client text;
  v_id     bigint;
  v_status text;
  v_last   timestamptz;
  v_day    int;
  v_ua     text;
begin
  -- 허니팟: 봇이 채우면 저장하지 않고 조용히 성공 응답
  if coalesce(btrim(p_website), '') <> '' then
    return jsonb_build_object('ok', true, 'duplicate', false);
  end if;

  v_email := lower(btrim(coalesce(p_email, '')));
  if char_length(v_email) < 5 or char_length(v_email) > 200 then
    raise exception 'bad_email';
  end if;
  if v_email !~ '^[a-z0-9._%+-]{1,64}@[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$' then
    raise exception 'bad_email';
  end if;
  if v_email ~ '\.\.' then raise exception 'bad_email'; end if;

  v_source := left(coalesce(nullif(btrim(p_source), ''), 'home'), 32);
  v_client := nullif(btrim(coalesce(p_client, '')), '');
  v_ua     := left(coalesce(
                (nullif(current_setting('request.headers', true), '')::json ->> 'user-agent'),
                ''), 300);

  -- 도배 방지: 같은 브라우저 1분 1건 / 하루 8건
  if v_client is not null then
    select max(created_at) into v_last
      from public.yp_subscribers where client_id = v_client;
    if v_last is not null and v_last > now() - interval '1 minute' then
      raise exception 'too_fast';
    end if;
    select count(*) into v_day
      from public.yp_subscribers
     where client_id = v_client and created_at > now() - interval '1 day';
    if v_day >= 8 then
      raise exception 'daily_limit';
    end if;
  end if;

  -- 중복 가입: 새 행을 만들지 않고 기존 1건 유지(수신거부 상태면 다시 활성)
  select id, status into v_id, v_status
    from public.yp_subscribers where lower(email) = v_email;

  if v_id is not null then
    if v_status <> 'active' then
      update public.yp_subscribers
         set status = 'active', updated_at = now()
       where id = v_id;
    end if;
    return jsonb_build_object('ok', true, 'duplicate', true);
  end if;

  insert into public.yp_subscribers (email, source, page_url, client_id, user_agent)
  values (v_email, v_source, left(coalesce(p_page, ''), 500), v_client, v_ua);

  return jsonb_build_object('ok', true, 'duplicate', false);
end $$;

revoke all on function public.yp_add_subscriber(text, text, text, text, text) from public;
grant execute on function public.yp_add_subscriber(text, text, text, text, text)
  to anon, authenticated;

-- ---------- 4. 운영자 확인용 ----------
-- select id, email, status, source,
--        to_char(created_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as at
--   from public.yp_subscribers order by id desc limit 50;
-- select count(*) filter (where status = 'active') as active,
--        count(*) as total from public.yp_subscribers;
