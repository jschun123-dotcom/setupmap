/** 'sd@<40자 커밋>' 을 여덟 자로 줄여 보인다. 다른 판 이름은 그대로 둔다. */
export const shortVersion = (label: string) => label.replace(/@([0-9a-f]{8})[0-9a-f]{32}$/, '@$1')
