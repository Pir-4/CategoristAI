import type { Messages } from "./en";

// The domain's words (GLOSSARY.md), the same on every screen: Account — счёт,
// Alias — псевдоним, Product — продукт, Opening Balance — начальный баланс,
// Draft — черновик, statement — выписка. A bank's own names (“Current”,
// “GBP Savings”) stay as the bank writes them: they are matched by letter.
export const ru: Messages = {
  language: "Язык",
  cancel: "Отмена",
  tryAgain: "Повторить",

  shell: {
    accounts: "Счета",
    toggleNavigation: "Открыть или закрыть меню",
    signedInAs: (login) => `Вы вошли как ${login}`,
    logOut: "Выйти",
    loggedOutHereOnly: "Выход выполнен только на этом устройстве",
    loggedOutHereOnlyWhy: "Не удалось связаться с сервером, чтобы завершить сеанс.",
  },

  auth: {
    logInTitle: "Вход",
    logIn: "Войти",
    signUpTitle: "Регистрация",
    signUp: "Зарегистрироваться",
    login: "Логин",
    password: "Пароль",
    confirmPassword: "Повторите пароль",
    showPassword: "Показать или скрыть пароль",
    passwordsDiffer: "Пароли не совпадают",
    logInFailed: "Не удалось войти",
    signUpFailed: "Не удалось зарегистрироваться",
    newHere: "Ещё нет логина?",
    haveLogin: "Уже есть логин?",
  },

  accounts: {
    title: "Счета",
    add: "Добавить счёт",
    edit: "Изменить счёт",
    showClosed: "Показать закрытые",
    loadFailed: "Не удалось загрузить счета",
    banksLoadFailed: "Не удалось загрузить список банков",
    closeFailed: (name) => `Не удалось закрыть счёт${name === undefined ? "" : ` «${name}»`}`,
    reopenFailed: (name) =>
      `Не удалось снова открыть счёт${name === undefined ? "" : ` «${name}»`}`,
    none: "Счетов пока нет",
    noneHint: "Добавьте первый счёт, который хотите учитывать: текущий или один карман накоплений.",
    allClosed: "Все ваши счета закрыты",
    allClosedHint: "Включите «Показать закрытые», чтобы посмотреть их или открыть снова.",
    name: "Название",
    bank: "Банк",
    product: "Продукт",
    currency: "Валюта",
    actions: "Действия",
    actionsFor: (name) => `Действия со счётом ${name}`,
    closed: "Закрыт",
    editAction: "Изменить",
    closeAction: "Закрыть",
    reopenAction: "Открыть снова",
    deleteAction: "Удалить",
  },

  accountForm: {
    saveFailed: "Не удалось сохранить счёт",
    save: "Сохранить",
    fixed: "Потом изменить нельзя.",
    nameHint: "Ваше собственное название. Его можно изменить в любой момент.",
    nameMissing: "Введите название",
    nameTaken: (name) => `У вас уже есть открытый счёт «${name}». Этот всё равно можно сохранить.`,
    bankMissing: "Выберите банк",
    bankFirst: "Сначала выберите банк",
    productHint: "Как банк называет этот вид счёта.",
    productMissing: "Выберите продукт",
    currencyMissing: "Выберите валюту",
    aliases: "Псевдонимы",
    aliasesHint:
      "Как этот счёт называют выписки других ваших счетов. Перевод, в котором встретился псевдоним, считается перемещением своих денег, а не тратой. После каждого нажмите Enter. Необязательно.",
    pocketExample: (bank, example) =>
      `Карман: его название в приложении, записанное так, как это делает ${bank}, например «${example}».`,
    personalExample:
      "Личный счёт: имя владельца, как оно записано в банке, например «Alex Example».",
    jointExample: "Совместный счёт: скопируйте его название из выписки, где есть перевод на него.",
    aliasesLater:
      "Псевдоним действует только на будущие загрузки: добавьте его до загрузки выписки.",
    probablyCalled: (bank) => `Скорее всего, ${bank} называет его так:`,
    addAlias: (alias) => `Добавить «${alias}»`,
    midLife: "Моя выписка начинается не со дня открытия счёта",
    openingBalance: "Начальный баланс",
    openingBalanceHint:
      "Баланс прямо перед первой строкой выписки. Меньше нуля, если счёт был в минусе.",
    openingBalanceMissing: "Введите баланс",
    openingDate: "Дата начального баланса",
    openingDateHint: "Дата этой первой строки.",
    openingDateMissing: "Введите дату",
  },

  deleteAccount: {
    title: "Удалить счёт",
    warning: (name) =>
      `Счёт «${name}» будет удалён вместе с начальным балансом. Отменить это нельзя.`,
    deleteFailed: "Не удалось удалить счёт",
    closeFailed: "Не удалось закрыть счёт",
    closeInstead: "Закрыть вместо удаления",
    confirm: "Удалить",
  },

  errors: {
    unreachable: "Не удалось связаться с сервером. Проверьте соединение и попробуйте ещё раз.",
    failed: (status) => `Запрос не выполнен, код ответа ${status}`,
    byCode: {
      invalid_credentials: "Неверный логин или пароль",
      invalid_token: "Сеанс недействителен. Войдите снова.",
      token_expired: "Сеанс истёк. Войдите снова.",
      login_already_taken: "Этот логин уже занят",
      account_not_found: "Счёт не найден",
      account_product_unknown: "У этого банка нет такого продукта",
      account_has_open_draft:
        "У этого счёта есть незавершённый черновик. Подтвердите или отмените его, прежде чем закрывать счёт.",
      account_has_uploads:
        "В этот счёт уже загружали выписки, поэтому удалить его нельзя. Закрытый счёт сохраняет свою историю.",
      request_validation_failed: "Сервер не принял эти данные",
      http_error: "Сервер отклонил запрос",
      internal_error: "Внутренняя ошибка сервера",
    },
    // “Символов: 3” rather than “3 символа”: no plural form to pick.
    byRule: {
      string_too_short: ({ min_length }) => `Слишком коротко. Минимум символов: ${min_length}`,
      string_too_long: ({ max_length }) => `Слишком длинно. Максимум символов: ${max_length}`,
      password_too_long: ({ max_bytes }) =>
        `Слишком длинный пароль. Максимум байт в UTF-8: ${max_bytes} (русская буква занимает два)`,
      decimal_parsing: () => "Введите число",
      decimal_max_digits: ({ max_digits }) => `Слишком большое число. Максимум цифр: ${max_digits}`,
      decimal_whole_digits: ({ whole_digits }) =>
        `Слишком большое число. Максимум цифр до запятой: ${whole_digits}`,
      decimal_max_places: ({ decimal_places }) => `Максимум цифр после запятой: ${decimal_places}`,
      date_parsing: () => "Введите правильную дату",
      date_from_datetime_parsing: () => "Введите правильную дату",
    },
  },
};
