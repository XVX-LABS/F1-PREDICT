import { NavLink } from 'react-router-dom';

const links = [
  { to: '/', label: 'Predictions', end: true },
  { to: '/drivers', label: 'Drivers', end: false },
  { to: '/replay', label: 'Replay', end: false },
  { to: '/accuracy', label: 'Accuracy', end: false },
];

export default function Navigation() {
  return (
    <header className="site-header">
      <nav className="nav-inner" aria-label="Main navigation">
        <NavLink className="wordmark" to="/" aria-label="F1 Predict home">
          <span className="wordmark-mark">F1</span>
          <span>Predict</span>
        </NavLink>
        <ul className="nav-links">
          {links.map((link) => (
            <li key={link.to}>
              <NavLink to={link.to} end={link.end} className={({ isActive }) => `nav-link${isActive ? ' is-selected' : ''}`}>
                {link.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
