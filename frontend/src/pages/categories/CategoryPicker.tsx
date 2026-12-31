import { Combobox, Loader, ScrollArea, TextInput, useCombobox } from "@mantine/core";
import { type Ref, useEffect, useState } from "react";
import { ApiError, fieldErrors } from "../../api";
import { ErrorText, useMessages } from "../../i18n";
import {
  type Category,
  KINDS,
  underGroups,
  useCategories,
  useCategoryGroups,
  useCreateCategory,
} from "./queries";

// What the list offers besides Categories, whose own ids are UUIDs.
const CLEAR = "clear";

interface CategoryPickerProps {
  /** What is chosen now, by id. An archived Category shows its name too. */
  value: string | null;
  /**
   * Called with the choice, or with null when it is taken away. Also with the
   * same value when it is chosen again: the User looked at it and agrees. A
   * Category made here is passed on once it exists.
   */
  onChange: (id: string | null) => void;
  /** What it is the Category of, for a screen reader. */
  label: string;
  /** What the field says while nothing is chosen. By default it asks to choose. */
  placeholder?: string;
  size?: "xs" | "sm" | "md";
  ref?: Ref<HTMLInputElement>;
}

/**
 * Chooses one of the User's Categories by searching for its name, or makes the
 * one that is missing: offered once for each Kind, as spending first. Not
 * Mantine's Select: that marks its first option on every search, so Enter after
 * a misspelt name would make a new Category.
 */
export function CategoryPicker({
  value,
  onChange,
  label,
  placeholder,
  size = "sm",
  ref,
}: CategoryPickerProps) {
  const { categoryPicker: text, categories: headings } = useMessages();
  const categories = useCategories();
  const groups = useCategoryGroups();
  const create = useCreateCategory();
  // What the User is typing, or null while the field shows what is chosen.
  const [search, setSearch] = useState<string | null>(null);
  const store = useCombobox({
    onDropdownOpen: () => {
      create.reset();
      store.updateSelectedOptionIndex("active", { scrollIntoView: true });
    },
    onDropdownClose: () => {
      setSearch(null);
      store.resetSelectedOption();
    },
  });

  const chosen = categories.data?.find((each) => each.id === value);
  const active = categories.data?.filter((each) => each.is_active) ?? [];
  const typed = search?.trim() ?? "";
  const found = active.filter((each) => sameCase(each.name).includes(sameCase(typed)));
  // Without a group, or when they could not be read, it is a plain list. A
  // heading with nothing to choose under it would only be in the way.
  const sections = underGroups(found, groups.data ?? []).filter(
    (section) => section.categories.length > 0,
  );
  const hasGroups = groups.data !== undefined && groups.data.length > 0;
  const missing = typed !== "" && !active.some((each) => sameCase(each.name) === sameCase(typed));

  // Enter takes the first Category found, and never an offer to make one:
  // that takes an arrow or a click.
  const marksFirst = typed !== "" && found.length > 0;
  const { selectFirstOption, resetSelectedOption } = store;
  useEffect(() => {
    if (marksFirst) {
      selectFirstOption();
    } else if (search !== null) {
      resetSelectedOption();
    }
  }, [marksFirst, search, selectFirstOption, resetSelectedOption]);

  function choose(option: string) {
    store.closeDropdown();
    const kind = KINDS.find((each) => option === createOption(each));
    if (kind) {
      // The promise and not `onSuccess`: that is not called once the picker is
      // gone, as on a page of the list the User has left meanwhile.
      create.mutateAsync({ name: typed, kind }).then(
        (created) => onChange(created.id),
        () => {}, // Shown from `create.error`.
      );
    } else {
      onChange(option === CLEAR ? null : option);
    }
  }

  return (
    <Combobox store={store} size={size} onOptionSubmit={choose} readOnly={create.isPending}>
      <Combobox.Target withExpandedAttribute autoComplete="off">
        <TextInput
          ref={ref}
          aria-label={label}
          size={size}
          // Whether a row has a Category is not known yet, so nothing is claimed.
          // The groups are waited for too: they would reorder an open list, and
          // what is marked in it is marked by its place.
          disabled={categories.data === undefined || groups.isPending}
          placeholder={categories.data && (placeholder ?? text.choose)}
          readOnly={create.isPending}
          value={search ?? (create.isPending ? create.variables.name : (chosen?.name ?? ""))}
          onChange={(event) => {
            store.openDropdown();
            setSearch(event.currentTarget.value);
          }}
          // Selected, so that typing replaces the name instead of adding to it.
          onFocus={(event) => {
            event.currentTarget.select();
            store.openDropdown();
          }}
          onClick={(event) => {
            if (search === null) {
              event.currentTarget.select();
            }
            store.openDropdown();
          }}
          onBlur={() => store.closeDropdown()}
          rightSection={create.isPending ? <Loader size="xs" /> : <Combobox.Chevron size={size} />}
          rightSectionPointerEvents="none"
          error={create.error && <Refusal of={create.error} />}
        />
      </Combobox.Target>
      <Combobox.Dropdown>
        <Combobox.Options aria-label={label}>
          <ScrollArea.Autosize mah={220} type="scroll">
            {/* Only an open list has its options: a page has a picker in every row. */}
            {store.dropdownOpened && (
              <>
                {value !== null && search === null && (
                  <Combobox.Option value={CLEAR} c="dimmed">
                    {text.clear}
                  </Combobox.Option>
                )}
                {sections.map((section) => {
                  const options = section.categories.map((each) => (
                    <Combobox.Option key={each.id} value={each.id} active={each.id === value}>
                      {each.name}
                    </Combobox.Option>
                  ));
                  return hasGroups ? (
                    <Combobox.Group
                      key={section.group?.id ?? null}
                      label={section.group?.name ?? headings.noGroup}
                    >
                      {options}
                    </Combobox.Group>
                  ) : (
                    options
                  );
                })}
                {missing &&
                  KINDS.map((kind) => (
                    <Combobox.Option key={kind} value={createOption(kind)}>
                      {text.create[kind](typed)}
                    </Combobox.Option>
                  ))}
                {active.length === 0 && !missing && <Combobox.Empty>{text.none}</Combobox.Empty>}
              </>
            )}
          </ScrollArea.Autosize>
        </Combobox.Options>
      </Combobox.Dropdown>
    </Combobox>
  );
}

/** The offer to make a Category of this Kind. */
function createOption(kind: Category["kind"]) {
  return `create-${kind}`;
}

/** Names are one name whatever their case, as the backend compares them. */
function sameCase(name: string) {
  return name.toLowerCase();
}

/** Why a Category could not be made from the picker, and what to do about it. */
function Refusal({ of: error }: { of: Error }) {
  const { categoryPicker: text } = useMessages();
  const archived =
    error instanceof ApiError && error.envelope?.code === "category_name_taken_by_archived";
  return (
    <>
      <ErrorText of={fieldErrors(error).name ?? error} />
      {archived && `. ${text.archivedHint}`}
    </>
  );
}
