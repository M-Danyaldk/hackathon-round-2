import React, { useEffect, useRef, useState } from 'react';
import './auth.css';
import storefront from './storefront.webp';

const h = React.createElement;
const icons = {
  store: 'M3 9l2-5h14l2 5v2a3 3 0 0 1-4.5 2.6A3 3 0 0 1 12 13a3 3 0 0 1-4.5.6A3 3 0 0 1 3 11V9zm0 0h18M5 14v7h14v-7m-9 7v-5h4v5',
  bag: 'M5 8h14l1 13H4L5 8zm4 2V6a3 3 0 0 1 6 0v4',
  user: 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2m12-14a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  lock: 'M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  eyeOff: 'm3 3 18 18M10.5 5.1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3 3.6M6 6.7A17 17 0 0 0 2 12s3.6 7 10 7a10 10 0 0 0 4-.9',
  phone: 'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zm4 16h2',
  arrow: 'M3 12h17m-6-6 6 6-6 6',
  shield: 'm12 2 8 4v5c0 5-3.3 8.5-8 11-4.7-2.5-8-6-8-11V6l8-4zm-4 10 3 3 5-6',
  message: 'M21 11a9 8 0 0 1-9 8H8l-5 3 1-5a8 8 0 0 1-1-6 9 8 0 0 1 18 0ZM7 10h10m-10 4h7',
  mic: 'M9 5a3 3 0 1 1 6 0v7a3 3 0 0 1-6 0V5zm-4 6v1a7 7 0 0 0 14 0v-1m-7 8v3',
  image: 'M3 3h18v18H3zm0 15 5-6 4 4 4-5 5 6M9 8h.01',
};

function Icon({ name }) {
  return h('svg', {
    'aria-hidden': true, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
    strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round',
  }, h('path', { d: icons[name] }));
}

function AuthBrand() {
  const channels = [['message', 'Type a list'], ['mic', 'Send a voice note'], ['image', 'Upload a photo']];
  return h('aside', { className: 'auth-brand' },
    h('div', { className: 'auth-wordmark' },
      h('span', { className: 'auth-logo' }, h(Icon, { name: 'store' })),
      h('div', null,
        h('strong', null, 'kiryana', h('span', null, 'OS')),
        h('small', null, 'Smart store operations'))),
    h('div', { className: 'auth-hero' },
      h('span', { className: 'auth-tag' }, 'Built for local commerce'),
      h('p', { className: 'auth-headline' }, 'Your neighbourhood store.',
        h('span', null, 'Now a little smarter.')),
      h('p', { className: 'auth-intro' },
        'From everyday groceries to wholesale orders — one connected place for customers, stock, billing and shop owners.'),
      h('div', { className: 'auth-art' },
        h('img', { src: storefront, alt: '', width: 450, height: 286 }),
        h('ul', { className: 'auth-channels' }, channels.map(([icon, label]) =>
          h('li', { key: icon }, h(Icon, { name: icon }), label))))),
    h('footer', { className: 'auth-brand-footer' },
      h('span', null, 'Made for kiryana & wholesale stores'),
      h('span', { className: 'auth-location' }, 'Pakistan')));
}

function AuthField({ label, icon, showPassword, ...input }) {
  return h('div', { className: 'auth-field' },
    h('label', { htmlFor: input.id }, label),
    h('div', { className: 'auth-input' },
      h(Icon, { name: icon }),
      h('input', input),
      showPassword && h('button', {
        type: 'button', className: 'auth-visibility', onClick: showPassword,
        'aria-label': input.type === 'password' ? 'Show password' : 'Hide password',
      }, h(Icon, { name: input.type === 'password' ? 'eye' : 'eyeOff' }))));
}

const roles = [
  { id: 'owner', label: 'Store owner', description: 'Manage your shop', icon: 'store' },
  { id: 'customer', label: 'Customer', description: 'Order groceries', icon: 'bag' },
];

export function Login({ mode, shop, health, api, onLogin }) {
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), []);
  const owner = mode === 'owner';
  const registering = mode === 'register';
  const customerDisabled = health.data?.demo_mode === false;
  const alternate = registering ? 'Sign in' : 'Create account';

  async function submit(event) {
    event.preventDefault();
    if (pending.current || (!owner && customerDisabled)) return;
    const fields = new FormData(event.currentTarget);
    const body = owner
      ? { username: fields.get('username').trim(), password: fields.get('password') }
      : { phone: fields.get('phone').trim(), name: registering ? fields.get('name').trim() : '' };
    if (registering && !body.name) {
      setError('Enter your full name.');
      return;
    }
    const request = new AbortController();
    pending.current = request;
    setBusy(true);
    setError('');
    try {
      const result = await api(owner ? '/auth/owner/login' : '/auth/customer/session', {
        method: 'POST', body, signal: request.signal,
      });
      if (!request.signal.aborted) onLogin(result);
    } catch (requestError) {
      if (!request.signal.aborted) setError(requestError.message);
    } finally {
      pending.current = null;
      if (!request.signal.aborted) setBusy(false);
    }
  }

  return h('div', { className: 'auth-shell' },
    h(AuthBrand),
    h('main', { className: 'auth-main' },
      h('header', { className: 'auth-top' },
        h('span', null, h(Icon, { name: 'store' }), shop),
        h('a', { href: registering ? '#overview' : '#register' }, alternate, h(Icon, { name: 'arrow' }))),
      h('form', { className: 'auth-card', onSubmit: submit, 'aria-labelledby': 'auth-title' },
        h('p', { className: 'auth-eyebrow' }, registering ? 'Customer registration' : 'Welcome to KiryanaOS'),
        h('h1', { id: 'auth-title' }, registering ? 'Your shopping starts here.' : 'Welcome back.'),
        h('p', { className: 'auth-description' }, registering
          ? 'Create your customer profile and order groceries the way you like.'
          : owner ? 'Sign in to manage your shop, orders and inventory.' : 'Sign in with your mobile number to order groceries.'),
        h('nav', { className: 'auth-roles', 'aria-label': 'Account type' }, roles.map(role =>
          h('a', {
            key: role.id,
            href: role.id === 'owner' ? '#overview' : registering ? '#register' : '#chat',
            'aria-current': (role.id === 'owner') === owner ? 'true' : undefined,
          },
          h('span', { className: 'auth-role-icon' }, h(Icon, { name: role.icon })),
          h('span', null, h('strong', null, role.label), h('small', null, role.description))))),
        h('div', { className: 'auth-fields' },
          owner
            ? [
              h(AuthField, { key: 'username', id: 'username', name: 'username', label: 'Username',
                icon: 'user', autoComplete: 'username', placeholder: 'Enter your username', required: true, maxLength: 100 }),
              h(AuthField, { key: 'password', id: 'password', name: 'password', label: 'Password',
                icon: 'lock', type: passwordVisible ? 'text' : 'password', autoComplete: 'current-password',
                placeholder: 'Enter your password', required: true, showPassword: () => setPasswordVisible(!passwordVisible) }),
            ]
            : [
              registering && h(AuthField, { key: 'name', id: 'name', name: 'name', label: 'Full name',
                icon: 'user', autoComplete: 'name', placeholder: 'Enter your full name', required: true, maxLength: 100 }),
              h(AuthField, { key: 'phone', id: 'phone', name: 'phone', label: 'Mobile number',
                icon: 'phone', type: 'tel', autoComplete: 'tel', placeholder: '03XX XXXXXXX', required: true }),
            ]),
        (error || health.error || (!owner && customerDisabled)) &&
          h('p', { className: 'auth-error', role: 'alert' },
            error || (health.error ? 'Backend unavailable. Retrying the connection…' : 'Customer access is currently disabled.')),
        h('button', { className: 'auth-submit', type: 'submit', disabled: busy || (!owner && customerDisabled) },
          busy ? (registering ? 'Creating account…' : 'Signing in…')
            : owner ? 'Sign in to dashboard' : registering ? 'Create customer account' : 'Sign in to customer chat',
          h(Icon, { name: 'arrow' })),
        h('p', { className: 'auth-switch' }, registering ? 'Already a customer? ' : owner ? 'Here to shop? ' : 'New customer? ',
          h('a', { href: registering ? '#chat' : '#register' }, registering ? 'Sign in' : 'Create an account')),
        h('p', { className: 'auth-policy' }, h(Icon, { name: 'shield' }),
          owner ? 'Owner accounts are configured by the store administrator.'
            : 'New customer profiles start without approved credit.')),
      h('footer', { className: 'auth-footer' },
        h('span', null, '© 2026 KiryanaOS'), h('span', null, 'Local-first shop operations'))));
}
