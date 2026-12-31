import type { Schemas } from "../api";

/** The numbers a broken rule names, from the 422's `ctx`: `{ min_length: 3 }`. */
export type RuleContext = Record<string, unknown>;

/** What a refusal names, from the envelope's `details`: `{ account_product: "Current" }`. */
export type RefusalDetails = Record<string, unknown>;

/**
 * Every text the app shows, in English. `Messages` is taken from this object,
 * so a text added here fails the type check until ./ru.ts has it too.
 */
export const en = {
  language: "Language",
  cancel: "Cancel",
  tryAgain: "Try again",
  /** Beside a figure that is no amount, or could be two. */
  amountUnread: "Write the amount in digits, for example 1234.56",

  pages: {
    previous: "Previous page",
    next: "Next page",
  },

  shell: {
    accounts: "Accounts",
    categories: "Categories",
    statistics: "Statistics",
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
    balance: "Balance",
    /** Under the Balance, when it counts payments the bank has not booked yet. */
    pendingCounted: (figure: string) => `including pending: ${figure}`,
    nothingConfirmed: "Nothing confirmed yet",
    balancesLoadFailed: "Could not load the balances",
    actions: "Actions",
    actionsFor: (name: string) => `Actions for ${name}`,
    closed: "Closed",
    draft: "Draft",
    openDraft: "Open draft",
    editAction: "Edit",
    closeAction: "Close",
    reopenAction: "Reopen",
    deleteAction: "Delete",
  },

  accountPage: {
    toAccounts: "Back to accounts",
    missing: "There is no such account",
    missingWhy: "It was deleted, or the link is wrong.",
    pendingWhy: (pending: string, booked: string) =>
      `This already counts pending payments: ${pending}. The bank has not booked them yet. Without them it would be ${booked}.`,
    rename: "Rename",
    edit: "Edit",
    editAliases: "Edit aliases",
    noAliases: "None yet.",
    draftApart: "A statement is waiting to be confirmed. Its transactions are not here yet.",
    transactions: "Transactions",
    loadFailed: "Could not load the transactions",
    none: "No confirmed transactions yet.",
    reconciliationLoadFailed: "Could not load the last check against the bank",
    agreed: (day: string) => `Checked against your banking app on ${day}: the figures agreed.`,
    disagreed: (day: string, reported: string, computed: string, difference: string) =>
      `Checked against your banking app on ${day}: it showed ${reported}, and here it was ${computed}. Difference: ${difference}.`,
  },

  /** The Transactions that still need a Category: their number, and the switch that shows them. */
  leftToFile: {
    title: "Without a category",
    count: (count: string) => `Without a category: ${count}`,
    all: "All",
    shown: "Which transactions to show",
    nothing: "Nothing left to file: every transaction that needs a category has one.",
    countFailed: "Could not count the transactions without a category",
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
    filingStart: "File transactions from",
    filingStartHint:
      "Transactions you made before this day stay in the history, but do not count as left without a category. Leave it empty to file from the very beginning. You can change it at any time.",
    filingStartIncomplete: "Enter the whole date, or clear it",
    filingStartClear: "Clear the date",
    aliases: "Aliases",
    aliasesHint:
      "How statements of your other accounts name this one. A transfer that mentions an alias counts as between your accounts, not as spending. Press Enter after each. Optional.",
    pocketExample: (bank: string, example: string) =>
      `A pocket: its name in the app, written the way ${bank} does, such as “${example}”.`,
    personalExample:
      "A personal account: its owner’s name as the bank has it, such as “Alex Example”.",
    jointExample: "A joint account: copy its label from a statement that shows a transfer to it.",
    aliasesSaved: "Aliases apply to the statements already uploaded too.",
    namesFound:
      "Names in your statements that no account has yet. Most are other people: add one only if it is this account.",
    addName: "Add",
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

  /** What saving the aliases does to the transfers already uploaded. */
  aliasEffect: {
    title: "Transfers already uploaded will change",
    clearing: "Some of these transfers will lose their category",
    blocked: "The account cannot be saved with these aliases",
    checking: "Checking which transfers change",
    nothing: "No transfer already uploaded will change.",
    toInternal: (count: string) => `Will count as between your accounts: ${count}`,
    toExternal: (count: string) => `Will no longer count as between your accounts: ${count}`,
    name: (name: string, count: string) => `“${name}”: ${count}`,
    showAll: "Show all",
    showFewer: "Show fewer",
    categorised: (count: string) =>
      `Have a category now: ${count}. A transfer between your accounts never has one.`,
    inReimbursement: (count: string) =>
      `Split into purchases: ${count}. While they are, these aliases cannot be saved. Open each on its account’s page and undo its split first, or leave these aliases out.`,
    transfer: "Transfer",
    amount: "Amount",
    listedOf: (listed: string, total: string) => `The latest ${listed} of ${total} are listed.`,
    agree: "Clear the category of all these transfers",
    agreeFinal: "Removing the alias later will not bring the categories back.",
    agreeMissing: "Tick this to save: without it nothing changes",
    agreeOutdated:
      "The categories of these transfers changed while the list was open. Check it again, then tick this.",
    failed: "Could not check which transfers change",
    failedWhy:
      "You can still save, only without seeing them first. If any of them has a category or is split into purchases, nothing will be saved.",
  },

  /** The names external transfers carry, to pick aliases from. */
  transferNames: {
    title: "Names in the transfers",
    why: "These transfers count as money leaving your accounts or coming into them. If a name is another account of yours, pick that account: transfers naming it will count as between your accounts, in every statement. If it is not, press “Not my account” and it will not be offered again. You can confirm the statement without any of this.",
    loadFailed: "Could not load the names in the transfers",
    transfers: (count: string) => `Transfers: ${count}`,
    accountFor: (name: string) => `Your account called “${name}”`,
    pick: "Is it your account?",
    closed: (account: string) => `${account} (closed)`,
    notAnAlias:
      "Too short or too long to be an alias. Part of a long name can be one: type it in the account’s form.",
    noOther: "You have no other account yet",
    noOtherWhy:
      "If one of these names is yours, add an account for it: its form offers these names as aliases. The draft stays as it is.",
    toAccounts: "Go to accounts",
    add: "Add alias",
    addFailed: "The alias was not added",
    notMine: "Not my account",
    notMineName: (name: string) => `“${name}” is not my account`,
    takeBack: "Offer again",
    takeBackName: (name: string) => `Offer “${name}” again`,
    markFailed: "The name was not changed",
    outside: (count: string) => `Not my accounts: ${count}`,
    outsideWhy:
      "You said these names are not your accounts, so they are not offered. Their transfers count as before.",
    hideOutside: "Hide names that are not my accounts",
    showMore: (count: string) => `Show more: ${count}`,
    showFewer: "Show fewer",
  },

  deleteAccount: {
    title: "Delete account",
    warning: (name: string) =>
      `“${name}” will be deleted together with its opening balance. This cannot be undone.`,
    aliasesGo:
      "Transfers recognised by its aliases will no longer count as between your accounts, unless another account has the same alias.",
    clearFirst:
      "Edit the account and remove its aliases there first: you will see these transfers and can agree to clear their categories. Then delete it.",
    deleteFailed: "Could not delete the account",
    closeFailed: "Could not close the account",
    closeInstead: "Close account instead",
    confirm: "Delete",
  },

  arranging: {
    up: "Move up",
    down: "Move down",
    failed: "Could not change the order",
  },

  categories: {
    title: "Categories",
    add: "Add category",
    edit: "Edit category",
    showArchived: "Show archived",
    loadFailed: "Could not load your categories",
    bringBackFailed: "Could not bring the category back",
    none: "No categories yet",
    noneHint:
      "A category says what money was for: groceries, rent, your salary. You file transactions under your own categories to see where the money goes. Create the first one.",
    allArchived: "All your categories are archived",
    allArchivedHint: "Turn on “Show archived” to see them or bring one back.",
    name: "Name",
    description: "Description",
    actions: "Actions",
    actionsFor: (name: string) => `Actions for ${name}`,
    archived: "Archived",
    /** The Category Kinds, in the form and beside a category that is not spending. */
    kinds: { spending: "Spending", income: "Income", savings: "Savings" },
    editAction: "Edit",
    moveAction: "Move to a group",
    moveFailed: "Could not move the category",
    archiveAction: "Archive",
    bringBackAction: "Bring back",
    addGroup: "Add group",
    renameGroup: "Rename group",
    actionsForGroup: (name: string) => `Actions for the group ${name}`,
    renameGroupAction: "Rename",
    deleteGroupAction: "Delete",
    /** The heading over the categories that are in no group, here and in the picker. */
    noGroup: "Without a group",
    emptyGroup: "No categories here yet. Drag one here, or move it from its menu.",
    archivedGroup: "All categories of this group are archived.",
  },

  categoryForm: {
    saveFailed: "Could not save the category",
    save: "Save",
    nameHint: "Your own word for it. Renaming keeps everything filed there.",
    nameMissing: "Enter a name",
    kind: "What its money is",
    kindHint:
      "Statistics count it by this, whatever the bank calls a payment. You can change it at any time.",
    savingsHint:
      "Put aside somewhere that is not one of your accounts here, such as with a broker. What you take back belongs here too.",
    descriptionHint: "What belongs here, to tell two close categories apart. Optional.",
    group: "Group",
    groupHint: "The heading it is listed under. Optional.",
    bringBackWhy:
      "You can bring the archived one back as it was, with everything filed there, instead of choosing another name. What you typed here will not be saved.",
    bringBack: (name: string) => `Bring back “${name}”`,
  },

  moveCategory: {
    title: "Move to a group",
    which: (name: string) => `Where to list “${name}”`,
    noGroups: "You have no groups yet. Add one, then move the category there.",
    confirm: "Move",
  },

  archiveCategory: {
    title: "Archive category?",
    what: (name: string) =>
      `“${name}” will no longer be offered for new transactions. Everything already filed there stays, and you can bring the category back at any time.`,
    failed: "Could not archive the category",
    confirm: "Archive",
  },

  groupForm: {
    saveFailed: "Could not save the group",
    save: "Save",
    nameHint: "A heading for several categories, such as “Essential” over groceries and rent.",
  },

  deleteGroup: {
    title: "Delete group?",
    what: (name: string) =>
      `Only the heading “${name}” will be deleted. Its categories stay, without a group, and so does everything filed under them.`,
    failed: "Could not delete the group",
    confirm: "Delete",
  },

  upload: {
    title: "Upload statement",
    hint: "Choose the CSV file your bank exports for this account. Download a fresh one right before uploading: then its balance is the one your banking app shows.",
    choose: "Choose file",
    chooseAnother: "Choose another file",
    working: (file: string) => `Reading “${file}”…`,
    refused: (file: string) => `“${file}” was not uploaded`,
  },

  draft: {
    toAccounts: "Back to accounts",
    loadFailed: "Could not load the statement",
    missing: "There is no such draft",
    missingWhy: "It was discarded, or the link is wrong.",
    confirmed: "This statement is confirmed",
    confirmedWhy: "Its transactions are part of the account’s history and cannot be discarded.",
    noNewRows: "No new transactions",
    noFileName: "File without a name",
    balance: "Balance",
    calculated: "Calculated",
    reported: "In the statement",
    difference: "Difference",
    settledOnly: "Without pending payments: a statement does not count them either.",
    noBankFigure:
      "There is no bank figure to compare with here. A savings pocket’s own statement is one such case: it has a balance, but not one that fits this check.",
    divergedAtRow: (row: number) =>
      `The figures first differ at row ${row} of the file, not counting the header`,
    divergedEarlier: "The figures first differ at a transaction uploaded earlier",
    divergedFigures: (calculated: string, reported: string) =>
      `After it: ${calculated} calculated, ${reported} in the statement.`,
    failedRows: (count: string) => `Failed rows: ${count}`,
    failedRowsWhy:
      "They are not in this draft, so its balance may be wrong. They are listed above, each with its reason.",
    failedByUs: "Some failed because of a fault in this app, not because of your file.",
    question: (figure: string) => `Does your banking app show ${figure} now?`,
    settledAndPending: (settled: string, pending: string) =>
      `That is ${settled} settled, as above, and ${pending} pending.`,
    confirmFinal:
      "Once confirmed, the statement is part of the account’s history and cannot be discarded.",
    yes: "Yes, confirm",
    no: "No, another figure",
    appFigure: "Balance in the banking app",
    appFigureMissing: "Enter the figure your app shows",
    differenceWhy:
      "Calculated minus what the app shows. The balance here does not change by it: the difference is only recorded, and you can confirm anyway.",
    differenceIs: (merchant: string) =>
      `This is exactly the pending payment “${merchant}”, which this statement does not have. Say above what became of it, and the figures will agree.`,
    confirmFigure: "Confirm with this figure",
    back: "Back",
    confirmFailed: "Could not confirm the statement",
    confirmedNotice: "Statement confirmed",
    confirmedBalance: (account: string, figure: string) => `“${account}” now holds ${figure}.`,
    differenceRecorded: (difference: string) =>
      `The difference with your banking app is recorded: ${difference}.`,
    countingLeft: "Counting the transactions without a category…",
    leftToFile: (account: string, count: string) =>
      `Transactions without a category in “${account}”: ${count}`,
    leftToFileWhy:
      "This counts the whole account, not only this statement. If you leave it for later, the number stays beside the account.",
    fileNow: "File now",
    fileLater: "Later",
    discard: "Discard draft",
    discardTitle: "Discard draft?",
    discardWarning: (account: string) =>
      `This statement and its transactions will be removed from “${account}”. Everything confirmed earlier stays. This cannot be undone.`,
    discardFailed: "Could not discard the draft",
  },

  missingPayments: {
    title: "Pending payments this statement does not have",
    why: "The statement covers their days but does not list them, and they still count in the balance. What became of each? Nothing changes in the account until you confirm the statement.",
    loadFailed: "Could not load the pending payments",
    which: (merchant: string, amount: string, day: string) => `“${merchant}”, ${amount}, ${day}`,
    same: "It is another transaction",
    sameWhy:
      "The bank changed its amount or time. One transaction will be left, with your category and note.",
    noCandidates: "There is no transaction like it near that day.",
    choose: "Which one",
    choosePlaceholder: "Choose a transaction",
    cancelled: "The bank cancelled it",
    cancelledWhy: "It stays in the history but no longer counts in the balance.",
    stillPending: "Still pending",
    stillPendingWhy: "It goes on counting in the balance.",
    notSaved: "Could not save the answer",
  },

  rowReport: {
    title: "Rows of the file",
    unavailable:
      "The details are not available: this statement was uploaded before the app kept them.",
    added: "Added",
    updated: "Updated",
    known: "Already known",
    skipped: "Left out",
    otherProduct: "Another product",
    failed: "Failed",
    total: (count: string) => `Rows in the file: ${count}.`,
    otherProductWhy:
      "Those of another product, such as savings exported in the same file, do not belong to this account: they are counted, not listed.",
    updatedWhy:
      "Updated are the payments that were pending: the bank has booked or cancelled them since.",
    cut: (count: string) => `Only the first ${count} are listed.`,
    place: (row: number, line: number) => `Row ${row} (line ${line}):`,
    numbering:
      "A row is counted without the header. The line, in brackets, is its place in the file itself.",
  },

  batchRows: {
    title: "Transactions",
    loadFailed: "Could not load the transactions",
    allKnown: "Nothing new: the account already has every transaction of this statement.",
    noneAdded: "Nothing new: no transaction was added from this statement.",
  },

  transactionTable: {
    row: "Row",
    rowNumber: (row: number) => `Row ${row}`,
    date: "Date",
    description: "Description",
    type: "Type",
    amount: "Amount",
    category: "Category",
    fee: (amount: string) => `fee ${amount}`,
    wasPending: "Was pending",
    nameBefore: (merchant: string) => `was “${merchant}”`,
  },

  transactionCategory: {
    /** In place of the invitation to choose, on a row that need not be filed. */
    notAsked: "—",
    /** For a screen reader: which row the picker is in. */
    of: (merchant: string | null) => (merchant === null ? "Category" : `Category of ${merchant}`),
    notSaved: (merchant: string | null) =>
      `Category not saved${merchant === null ? "" : ` for “${merchant}”`}`,
  },

  categoryPicker: {
    choose: "Choose a category",
    clear: "No category",
    /** Spending is the usual case, so it is not said. */
    create: {
      spending: (name: string) => `Create “${name}”`,
      income: (name: string) => `Create “${name}” as income`,
      savings: (name: string) => `Create “${name}” as savings`,
    },
    none: "No categories yet. Type a name to create the first one.",
    archivedHint: "Bring it back on the Categories page, or use another name.",
  },

  /** The User's own words on a Transaction (GLOSSARY: Note). */
  transactionNote: {
    label: "Note",
    add: "Add a note",
    edit: "Edit note",
    save: "Save",
  },

  /** A Spread Payment (GLOSSARY): one payment for several months. */
  transactionSpread: {
    add: "Covers several months",
    edit: "Change months",
    covers: (period: string) => `Covers ${period}`,
    months: "How many months",
    firstMonth: "First month",
    limits: (min: number, max: number) => `From ${min} to ${max} months`,
    needsCategory: "Choose a category first: only then can a payment cover several months.",
    save: "Save",
    remove: "Remove months",
  },

  /** A Reimbursement (GLOSSARY): on the screen it is a transfer that was split. */
  split: {
    split: "Split",
    splitOf: (merchant: string | null) => (merchant === null ? "Split" : `Split ${merchant}`),
    purchases: "Purchases",
    purchasesOf: (merchant: string | null) =>
      merchant === null ? "Purchases" : `Purchases of ${merchant}`,
    done: "Split",
    left: (left: string) => `Split, ${left} left to account for`,
    /** One from before the Filing Start, or what is left could not be read. */
    inPart: "Split in part",
    title: "Split a transfer",
    why: "List what this transfer paid for. Each purchase counts in its own category.",
    loadFailed: "Could not load the purchases",
    gone: "This split is no longer there. Reload the page.",
    leftOf: (left: string, total: string) => `Left to account for: ${left} of ${total}`,
    nothingLeft: (total: string) => `All ${total} is accounted for.`,
    amount: "Amount",
    amountMissing: "Enter the amount",
    category: "Category",
    categoryMissing: "Choose a category",
    day: "Day",
    dayIncomplete: "Enter the whole date, or clear it",
    dayHint: (several: boolean) =>
      `The day of the ${several ? "earliest transfer" : "transfer"}, unless you change it.`,
    merchant: "Shop (optional)",
    description: "What was bought (optional)",
    add: "Add purchase",
    save: "Save",
    saveFailed: "Could not save the purchase",
    edit: "Edit",
    editOf: (purchase: string) => `Edit ${purchase}`,
    delete: "Delete",
    deleteOf: (purchase: string) => `Delete ${purchase}`,
    deleteFailed: "Could not delete the purchase",
    finish: "Done",
    undo: "Undo split",
    undoWhat: (several: boolean) =>
      `All the purchases listed here will be deleted. This cannot be undone. ${several ? "All the transfers listed here will be ordinary ones again, without a category." : "The transfer will be an ordinary one again, without a category."}`,
    undoLastWhat:
      "This is the only purchase of the split. If you delete it, the split is undone too: all its transfers will be ordinary ones again, without a category.",
    undoConfirm: "Delete purchases and undo",
    empty:
      "This split has no purchases left. Until you add one or undo the split, its transfers cannot be given a category.",
    undoFailed: "Could not undo the split",
    filed: (category: string | undefined) =>
      `This transfer is filed ${category === undefined ? "under a category" : `under “${category}”`}. Once it is split, its purchases have categories and the transfer itself has none. Clear its category first.`,
    clear: "Clear the category",
    clearFailed: "Could not clear the category",
    addTransfer: "Add another transfer",
    addTransferHint: "One you sent to pay for the same purchases, from any of your accounts.",
    addTransferFailed: "Could not add the transfer",
    transfersLoadFailed: "Could not load your transfers",
    noTransfers:
      "There is no other transfer to add. It has to be sent to someone else in the same currency, and still be without a category.",
    noTransferFound: "No such transfer",
    takeOut: "Take out",
    takeOutOf: (transfer: string) => `Take out ${transfer}`,
    takeOutFailed: "Could not take out the transfer",
  },

  statistics: {
    title: "Statistics",
    loadFailed: "Could not load the statistics",
    currency: "Currency",
    nothing: "Nothing to show yet",
    nothingHint:
      "Statistics are made of confirmed transactions that have a category. Upload a statement, create your categories, and give each transaction one. What was bought before the day an account is filed from does not count.",
    /** The table's name, for a screen reader. */
    table: (period: string, currency: string) =>
      `Income, spending and savings for ${period}, ${currency}`,
    scale: "Show by",
    scales: { year: "Year", month: "Month", week: "Week" },
    previous: { year: "Previous year", month: "Previous month", week: "Previous week" },
    next: { year: "Next year", month: "Next month", week: "Next week" },
    current: { year: "This year", month: "This month", week: "This week" },
    category: "Category",
    total: "Total",
    income: "Income",
    interest: "Interest",
    spending: "Spending",
    netIncome: "Net income",
    savingsRate: "Savings rate",
    putAside: "Put into savings",
    /** When more was put into savings than Net Income. */
    fromEarlier: (amount: string) =>
      `You put aside ${amount} more than you had left, so that part came from earlier money.`,
    provisional: "Provisional",
    provisionalWhy:
      "Some money in this period has no category yet and is in none of these figures.",
    earned: "Total income",
    spent: "Total spent",
    saved: "Total put into savings",
    notFiledIn: "Without a category, came in",
    notFiledOut: "Without a category, went out",
    /** Over the table, as the charts have a heading of their own. */
    byCategory: "By category",
    openHint: "Choose a figure to see what it is made of.",
    /** What a figure is made of, in the panel it opens. */
    entriesFailed: "Could not load what this figure is made of",
    noEntries: "There is nothing behind this figure any more.",
    /** Of a row that stays in the list after its category was changed. */
    notHereAnyMore: "Not in this figure any more",
    /** Under an amount the fee is part of. */
    withFee: (amount: string) => `with a fee of ${amount}`,
    /** The switch between two ways to count a payment for several months. */
    payments: "Payments that cover several months",
    asPaid: "As paid",
    spread: "Spread",
    spreadHint:
      "A payment that covers several months is divided equally between them. Which months it covers is set in the history of its account.",
    /** Of a payment for several months; no months when they were taken away since. */
    partOf: (whole: string, months: string | null) =>
      months === null ? `Part of ${whole}` : `Part of ${whole} for ${months}`,
    /** A purchase of a split that says neither where nor what. */
    purchase: "Purchase",
    paidBack: (merchant: string | null) =>
      merchant === null ? "Paid back by a transfer." : `Paid back to ${merchant}.`,
    /** Before a link for each account that has some, whatever period the page shows. */
    fileRest:
      "Transactions without a category, in all periods together, are in no total. Give them one:",
    leftOn: (account: string, count: string) => `${account} (${count})`,
    /** The button and the panel of switches behind it. */
    whatToShow: "What to show",
    whatToShowHint:
      "What you switch off is in no figure on this page. Transactions without a category go with their account.",
    switchesFailed: "Could not load your categories and accounts",
    partial: "Some categories or accounts are hidden",
    showEverything: "Show everything",
    /** How far the statements go, and the accounts that hold the rest back. */
    dataThrough: (day: string) => `Data through ${day}.`,
    behind: (accounts: string) => `No later statement yet: ${accounts}.`,
    dataUnknown: (accounts: string) =>
      `It is not known yet how far the data goes. Nothing booked by the bank: ${accounts}.`,
    charts: {
      title: "What spending is made of",
      /** With the category group that is opened. */
      titleOf: (group: string) => `What spending is made of: ${group}`,
      parts: "Show spending by",
      groups: "Groups",
      categories: "Categories",
      legend: "Colours",
      ring: (period: string) => `Spending in ${period} by its parts`,
      columns: (period: string) => `How spending changed in ${period}`,
      /** Before the names and amounts of those that came out below zero. */
      notInRing: "More was refunded than spent, so not in the ring:",
      nothing: "Nothing was spent here in this period.",
      listsFailed: "Could not load the categories for the charts",
      failed: "Could not show the charts",
      failedHint: "The table has the same figures. Reload the page to try again.",
    },
  },

  /** A month beside a Typical Month. Its months are written as the language writes them. */
  comparison: {
    title: "What differs from usual",
    loadFailed: "Could not compare this month with the others",
    typical: (month: string, count: string) =>
      `${month} is compared with a typical month: the middle value of the other full months, ${count} so far. The total has a middle value of its own, so the categories do not add up to it.`,
    previous: (month: string, other: string, count: string) =>
      `${month} is compared with ${other}. There is no typical month until three other months are full; full so far: ${count}.`,
    nothing: (month: string) =>
      `There is nothing to compare ${month} with yet. It takes a whole month before it, and statements that reach it.`,
    /** When there are months to compare it with, but not all accounts have statements for it. */
    waits: (month: string) =>
      `The statements do not reach ${month} yet, so there is nothing to compare so far.`,
    /** For a month the data does not cover to its end. */
    sameDays: (days: string) => `Only ${days} is counted, and as many days of any other month.`,
    /** Spending from the 1st of the month on, beside what the month is compared to. */
    pace: {
      lines: "Lines",
      chart: (month: string) => `Spending from the start of the month, day by day: ${month}`,
      /** Opens the same as a table. */
      inFigures: "Spending from the start of the month, day by day, in figures",
      day: "Day",
      /** Of a month the data does not cover to its end; `how` is one of the three below. */
      soFar: {
        typical_month: (day: string, how: string) =>
          `By ${day} you had spent ${how} by the same day of a typical month.`,
        previous_month: (day: string, how: string) =>
          `By ${day} you had spent ${how} by the same day of the previous month.`,
      },
      whole: {
        typical_month: (how: string) => `Over the whole month you spent ${how} in a typical month.`,
        previous_month: (how: string) =>
          `Over the whole month you spent ${how} in the previous month.`,
      },
      more: (amount: string) => `${amount} more than`,
      less: (amount: string) => `${amount} less than`,
      same: "as much as",
    },
    asUsual: "No category differs.",
    /** The column of what the month is compared to. */
    against: { typical_month: "Usual", previous_month: "Previous month" },
    difference: "Difference",
    /** The same on a phone, after the month's own figure. */
    beside: {
      typical_month: (amount: string) => `usually ${amount}`,
      previous_month: (amount: string) => `previously ${amount}`,
    },
    leftOut: "Months that are not full, and are left out of the typical month:",
    reasons: {
      filed_from_later: (accounts: string) => `filed only from a later day: ${accounts}`,
      data_ends_earlier: (accounts: string) =>
        `statements do not reach the end of the month: ${accounts}`,
      not_filed: (accounts: string) => `some transactions have no category: ${accounts}`,
    } satisfies Record<Schemas["LeftOutReason"], (accounts: string) => string>,
  },

  transactionTypes: {
    expense: "Spending",
    income: "Income",
    refund: "Refund",
    interest: "Interest",
    internal_transfer: "Between your accounts",
    external_transfer: "Transfer",
    opening_balance: "Opening balance",
  } satisfies Record<Schemas["TransactionType"], string>,

  /** What the bank says the money did. Settled is the usual case and is not shown. */
  bankStates: {
    pending: "Pending",
    reverted: "Reverted",
  } satisfies Record<Exclude<Schemas["BankState"], "settled">, string>,

  errors: {
    unreachable: "The server could not be reached. Check the connection and try again.",
    /** An answer that is not the backend's own, such as a proxy's error page. */
    failed: (status: number) => `Request failed with status ${status}`,
    // Both empty here: the backend writes its messages in English, and a copy
    // would only drift from them. Another language lists the ones a screen
    // can show, and falls back to the backend's text for the rest. A text that
    // names something from the refusal is a function of its `details`.
    byCode: {} as Partial<
      Record<
        // A row left out of a statement has a reason of its own kind.
        Schemas["ErrorCode"] | Schemas["SkipReason"],
        string | ((details: RefusalDetails) => string)
      >
    >,
    /** By the 422's rule (`type`), for a message beside a field. */
    byRule: {} as Partial<Record<string, (context: RuleContext) => string>>,
  },
};

export type Messages = typeof en;
