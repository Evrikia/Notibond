import { label as trLabel } from "./i18n";
import React, { useState } from "react";
import {
  UserRound,
  Bookmark,
  History,
  SlidersHorizontal,
  Shield,
  LogOut,
  Bell,
  Globe2,
  Camera,
  Download,
  LockKeyhole,
  Trash2,
  ArrowRight,
  Check,
} from "lucide-react";
import {
  api,
  read,
  write,
  Modal,
  Card,
  CountryPicker,
  Categories,
  age,
} from "./common";
export const defaultPref = {
  theme: "dark",
  translate: "en",
  ui: "en",
  countries: [],
  categories: [],
  remember: true,
  notify: false,
};
export function Auth({ ctx }) {
  const [reg, set] = useState(false),
    [err, error] = useState(""),
    [busy, spin] = useState(false);
  async function submit(e) {
    e.preventDefault();
    error("");
    spin(true);
    try {
      await api(
        "auth/" + (reg ? "register" : "login"),
        Object.fromEntries(new FormData(e.target)),
      );
      if (reg) await api("settings", ctx.pref, "PUT");
      const u = await api("me");
      ctx.account(u);
      ctx.close();
      ctx.notify("Signed in as " + u.name);
    } catch (e) {
      error(e.message);
    } finally {
      spin(false);
    }
  }
  return (
    <Modal
      title={reg ? "Create account" : "Sign in to Notibond"}
      close={ctx.close}
    >
      <form className="form" onSubmit={submit}>
        {reg && (
          <label>
            Name
            <input name="name" required maxLength="60" autoComplete="name" />
          </label>
        )}
        <label>
          Email
          <input type="email" required name="email" autoComplete="email" />
        </label>
        <label>
          Password
          <input
            type="password"
            required
            minLength="10"
            maxLength="160"
            name="password"
            placeholder="At least 10 characters"
            autoComplete={reg ? "new-password" : "current-password"}
          />
        </label>
        {err && <strong className="error">{err}</strong>}
        <button className="primary" disabled={busy}>
          {busy ? "Please wait…" : reg ? "Create account" : "Sign in"}
          <ArrowRight />
        </button>
        <button
          type="button"
          className="link"
          onClick={() => {
            set(!reg);
            error("");
          }}
        >
          {reg
            ? "Already have an account? Sign in"
            : "New to Notibond? Create an account"}
        </button>
      </form>
    </Modal>
  );
}
export default function Profile({ ctx }) {
  const {
    pref,
    update,
    user,
    data,
    history,
    saved,
    notify,
    show,
    account,
    navigate,
  } = ctx;
  const [tab, set] = useState("Saved"),
    [country, pick] = useState(false),
    [editing, edit] = useState(false),
    [name, rename] = useState(""),
    [avatar, pic] = useState(""),
    [action, security] = useState(""),
    [msg, error] = useState("");
  const tabs = [
    ["Saved", Bookmark],
    ["History", History],
    ["Preferences", SlidersHorizontal],
    ["Notifications", Bell],
    ["Privacy & security", Shield],
  ];
  const list = tab === "Saved" ? saved : history;
  const sign = (
    <button className="primary" onClick={() => show("auth")}>
      {trLabel("Sign in")}
    </button>
  );
  async function clear() {
    try {
      await ctx.record("clear");
      ctx.seen.current = [];
      if (!user) {
        write("history", []);
        write("seen", []);
      }
      ctx.visited([]);
      notify("Reading history cleared");
    } catch (e) {
      notify(e.message);
    }
  }
  async function file(e) {
    const item = e.target.files[0];
    if (!item) return;
    try {
      const bitmap = await createImageBitmap(item);
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 240;
      const size = Math.min(bitmap.width, bitmap.height);
      canvas
        .getContext("2d")
        .drawImage(
          bitmap,
          (bitmap.width - size) / 2,
          (bitmap.height - size) / 2,
          size,
          size,
          0,
          0,
          240,
          240,
        );
      pic(canvas.toDataURL("image/jpeg", 0.86));
    } catch {
      error("Select an image file.");
    }
  }
  return (
    <section className="profile">
      <div className="profileTop">
        <span className="avatar large">
          {user?.avatar ? (
            <img src={user.avatar} />
          ) : user ? (
            user.name[0].toUpperCase()
          ) : (
            <UserRound />
          )}
        </span>
        <div>
          <h2>{user ? user.name : trLabel("Guest reader")}</h2>
          <small>
            {user
              ? user.email
              : "Saved on this device. Sign in to sync across devices."}
          </small>
        </div>
        {user ? (
          <button
            className="outlined"
            onClick={() => {
              rename(user.name);
              pic(user.avatar);
              error("");
              edit(true);
            }}
          >
            {trLabel("Edit profile")}
          </button>
        ) : (
          sign
        )}
      </div>
      <div className="profileTabs">
        {tabs.map(([label, Icon]) => (
          <button
            key={label}
            className={tab === label ? "on" : ""}
            onClick={() => set(label)}
          >
            <Icon />
            {trLabel(label)}
          </button>
        ))}
      </div>
      {["Saved", "History"].includes(tab) ? (
        <>
          <div className="between">
            <h2>
              {trLabel(tab === "Saved" ? "Saved articles" : "Reading history")}{" "}
              · {list.length}
            </h2>
            {tab === "History" && !!history.length && (
              <button onClick={clear}>{trLabel("Clear history")}</button>
            )}
          </div>
          {list.length ? (
            <div className="feed grid">
              {list.map((r) => (
                <Card key={r.id} ctx={ctx} r={r} />
              ))}
            </div>
          ) : (
            <div className="empty">
              <Bookmark />
              <h2>
                {trLabel(
                  tab === "Saved"
                    ? "No saved articles yet"
                    : "No reading history",
                )}
              </h2>
              <button className="primary" onClick={() => navigate("/")}>
                {trLabel("Discover news")}
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="settings form">
          <h2>{trLabel(tab)}</h2>
          {tab === "Preferences" && (
            <>
              <label>{trLabel("Appearance")}</label>
              <div className="switch full">
                {["dark", "light", "system"].map((theme) => (
                  <button
                    key={theme}
                    className={pref.theme === theme ? "on" : ""}
                    onClick={() => update({ theme })}
                  >
                    {trLabel(theme[0].toUpperCase() + theme.slice(1))}
                  </button>
                ))}
              </div>
              <label>{trLabel("Preferred countries")}</label>
              <button className="outlined" onClick={() => pick(true)}>
                <Globe2 />
                {pref.countries.length
                  ? pref.countries.map((k) => data.countries[k].name).join(", ")
                  : trLabel("All countries")}
              </button>
              <label>{trLabel("Preferred categories")}</label>
              <Categories
                list={data.categories}
                selected={pref.categories}
                change={(categories) => update({ categories })}
              />
              <label>
                {trLabel("Application language")}
                <select
                  value={pref.ui}
                  onChange={(e) => update({ ui: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="fr">Français</option>
                  <option value="es">Español</option>
                </select>
              </label>
              <label>
                {trLabel("Article translation language")}
                <select
                  value={pref.translate}
                  onChange={(e) => update({ translate: e.target.value })}
                >
                  {Object.entries(data.languages)
                    .filter(([k]) => k !== "und")
                    .sort((a, b) => a[1].localeCompare(b[1]))
                    .map(([k, v]) => (
                      <option value={k} key={k}>
                        {v}
                      </option>
                    ))}
                </select>
              </label>
              <small>{trLabel("Changes are saved automatically.")}</small>
            </>
          )}
          {tab === "Notifications" &&
            (user ? (
              <>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={pref.notify}
                    onChange={(e) => update({ notify: e.target.checked })}
                  />
                  Daily in-app briefing for preferred countries and topics
                </label>
                {user.notifications.map((r) => (
                  <div className="between" key={r.id}>
                    {r.message}
                    <small>{age(r.created)}</small>
                  </div>
                ))}
                {!user.notifications.length && <p>No notifications yet.</p>}
              </>
            ) : (
              sign
            ))}
          {tab === "Privacy & security" && (
            <>
              <label className="check">
                <input
                  type="checkbox"
                  checked={pref.remember}
                  onChange={(e) => update({ remember: e.target.checked })}
                />
                Remember reading history and displayed stories
              </label>
              <small>
                Turning this off clears your reading history. Saved articles are
                kept separately.
              </small>
              <button className="outlined" onClick={clear}>
                {trLabel("Clear history")}
              </button>
              {user ? (
                <>
                  <a className="outlined" href="/api/export" download>
                    <Download />
                    Export my data
                  </a>
                  {Object.entries({
                    password: "Change password",
                    revoke: "Sign out other sessions",
                    delete: "Delete account",
                  }).map(([k, title]) => (
                    <button
                      key={k}
                      className={
                        k === "delete" ? "danger outlined" : "outlined"
                      }
                      onClick={() => {
                        security(k);
                        error("");
                      }}
                    >
                      {title}
                    </button>
                  ))}
                </>
              ) : (
                sign
              )}
            </>
          )}
        </div>
      )}
      {user && (
        <div className="row bottom">
          {!!user.admin && (
            <button className="outlined" onClick={() => navigate("/admin")}>
              Administration
            </button>
          )}
          <button
            onClick={async () => {
              try {
                await api("logout", {});
                account(null);
                set("Saved");
              } catch (e) {
                notify(e.message);
              }
            }}
          >
            <LogOut />
            {trLabel("Sign out")}
          </button>
        </div>
      )}
      {country && (
        <CountryPicker
          data={data.countries}
          initial={pref.countries}
          apply={(countries) => update({ countries })}
          close={() => pick(false)}
          showScope={false}
        />
      )}
      {editing && (
        <Modal title={trLabel("Edit profile")} close={() => edit(false)}>
          <form
            className="form"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                const v = await api("profile", { name, avatar }, "PUT");
                ctx.login({ ...user, ...v });
                edit(false);
              } catch (e) {
                error(e.message);
              }
            }}
          >
            {avatar && (
              <span className="avatar large">
                <img src={avatar} />
              </span>
            )}
            <label>
              Profile picture
              <input type="file" accept="image/*" onChange={file} />
            </label>
            {avatar && (
              <button type="button" onClick={() => pic(null)}>
                Remove picture
              </button>
            )}
            <label>
              Name
              <input
                value={name}
                required
                maxLength={60}
                onChange={(e) => rename(e.target.value)}
              />
            </label>
            {msg}
            <button className="primary">Save profile</button>
          </form>
        </Modal>
      )}
      {action && (
        <Modal
          title={
            action === "delete"
              ? "Delete account permanently"
              : "Confirm password"
          }
          close={() => security("")}
        >
          <form
            className="form"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api(
                  "security/" + action,
                  Object.fromEntries(new FormData(e.target)),
                );
                if (action === "delete") {
                  account(null);
                  navigate("/");
                }
                security("");
                notify("Account updated");
              } catch (e) {
                error(e.message);
              }
            }}
          >
            {action === "delete" && (
              <p>
                This permanently removes your account, saved articles, and
                history.
              </p>
            )}
            <label>
              Current password
              <input type="password" required name="password" />
            </label>
            {action === "password" && (
              <label>
                New password
                <input
                  type="password"
                  required
                  minLength="10"
                  name="new_password"
                />
              </label>
            )}
            {msg}
            <button className="primary">
              {action === "delete" ? "Permanently delete" : "Confirm"}
            </button>
          </form>
        </Modal>
      )}
    </section>
  );
}
