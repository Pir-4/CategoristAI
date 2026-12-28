import type { Schemas } from "../api";

/** The numbers a broken rule names, from the 422's `ctx`: `{ min_length: 3 }`. */
export type RuleContext = Record<string, unknown>;

/**
 * Every text the app shows, in English. `Messages` is taken from this object,
 * so a text added here fails the type check until ./ru.ts has it too.
 */
export const en = {
  language: "Language",
  cancel: "Cancel",
  tryAgain: "Try again",

  shell: {
    accounts: "Accounts",
    toggleNavigation: "Toggle navigation",
    signedInAs: (login: string) => `Signed in as ${login}`,
    logOut: "Log out",
    loggedOutHereOnly: "Logged out on this device only",
    loggedOutHereOnlyWhy: "The server could not be reached to end the session.",
  },

  auth: {
    logInTitle: "Log in",
    logIn: "Log in",
    signUpTitle: "Sign up",
    signUp: "Sign up",
    login: "Login",
    password: "Password",
    confirmPassword: "Confirm password",
    showPassword: "Show or hide the password",
    passwordsDiffer: "The passwords do not match",
    logInFailed: "Could not log in",
    signUpFailed: "Could not sign up",
    newHere: "New here?",
    haveLogin: "Already have a login?",
  },

  accounts: {
    title: "Accounts",
    add: "Add account",
    edit: "Edit account",
    showClosed: "Show closed",
    loadFailed: "Could not load your accounts",
    banksLoadFailed: "Could not load the banks",
    closeFailed: (name: string | undefined) =>
      `Could not close ${name === undefined ? "the account" : `“${name}”`}`,
    reopenFailed: (name: string | undefined) =>
      `Could not reopen ${name === undefined ? "the account" : `“${name}”`}`,
    none: "No accounts yet",
    noneHint:
      "Add the first account you want to track: a current account, or a single savings pocket.",
    allClosed: "All your accounts are closed",
    allClosedHint: "Turn on “Show closed” to look back at them or reopen one.",
    name: "Name",
    bank: "Bank",
    product: "Product",
    currency: "Currency",
    actions: "Actions",
    actionsFor: (name: string) => `Actions for ${name}`,
    closed: "Closed",
    editAction: "Edit",
    closeAction: "Close",
    reopenAction: "Reopen",
    deleteAction: "Delete",
  },

  accountForm: {
    saveFailed: "Could not save the account",
    save: "Save",
    fixed: "Cannot be changed later.",
    nameHint: "Your own label. You can change it at any time.",
    nameMissing: "Enter a name",
    nameTaken: (name: string) =>
      `You already have an open account called “${name}”. You can still save this one.`,
    bankMissing: "Pick a bank",
    bankFirst: "Pick a bank first",
    productHint: "What the bank calls this kind of account.",
    productMissing: "Pick a product",
    currencyMissing: "Pick a currency",
    aliases: "Aliases",
    aliasesHint:
      "How statements of your other accounts name this one. A transfer that mentions an alias counts as moving your own money, not as spending. Press Enter after each. Optional.",
    pocketExample: (bank: string, example: string) =>
      `A pocket: its name in the app, written the way ${bank} does, such as “${example}”.`,
    personalExample:
      "A personal account: its owner’s name as the bank has it, such as “Alex Example”.",
    jointExample: "A joint account: copy its label from a statement that shows a transfer to it.",
    aliasesLater: "An alias affects later uploads only: add it before you upload a statement.",
    probablyCalled: (bank: string) => `${bank} probably calls it`,
    addAlias: (alias: string) => `Add “${alias}”`,
    midLife: "My statement does not start from the day the account was opened",
    openingBalance: "Opening balance",
    openingBalanceHint:
      "The balance just before the first row of your statement. Below zero if the account was overdrawn.",
    openingBalanceMissing: "Enter the balance",
    openingDate: "Opening balance date",
    openingDateHint: "The date of that first row.",
    openingDateMissing: "Enter the date",
  },

  deleteAccount: {
    title: "Delete account",
    warning: (name: string) =>
      `“${name}” will be deleted together with its opening balance. This cannot be undone.`,
    deleteFailed: "Could not delete the account",
    closeFailed: "Could not close the account",
    closeInstead: "Close account instead",
    confirm: "Delete",
  },

  errors: {
    unreachable: "The server could not be reached. Check the connection and try again.",
    /** An answer that is not the backend's own, such as a proxy's error page. */
    failed: (status: number) => `Request failed with status ${status}`,
    // Both empty here: the backend writes its messages in English, and a copy
    // would only drift from them. Another language lists the ones a screen
    // can show, and falls back to the backend's text for the rest.
    byCode: {} as Partial<Record<Schemas["ErrorCode"], string>>,
    /** By the 422's rule (`type`), for a message beside a field. */
    byRule: {} as Partial<Record<string, (context: RuleContext) => string>>,
  },
};

export type Messages = typeof en;
