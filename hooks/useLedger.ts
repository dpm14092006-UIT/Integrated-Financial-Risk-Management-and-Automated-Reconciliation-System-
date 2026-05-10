
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

// Mock API functions - replace with actual API calls
const fetchTrialBalance = async (asOf: string, currency: string) => {
  console.log(`Fetching trial balance for ${asOf} in ${currency}`);
  // const response = await fetch(`/api/v1/trial-balance?as_of=${asOf}&currency=${currency}`);
  // if (!response.ok) throw new Error('Network response was not ok');
  // return response.json();
  return {};
};

const fetchAccountStatement = async (accountId: string, fromDate: string, toDate:string) => {
    console.log(`Fetching account statement for ${accountId} from ${fromDate} to ${toDate}`);
    return {};
}

const postJournalEntry = async (data: any) => {
    console.log('Posting journal entry', data);
    return { ok: true, data: { entry_ref: 'MAN-20231027-001' } };
}

const fetchChartOfAccounts = async () => {
    console.log('Fetching chart of accounts');
    return [];
}


export const useTrialBalance = (asOf: string, currency: string) => {
  return useQuery({
    queryKey: ['trial-balance', asOf, currency],
    queryFn: () => fetchTrialBalance(asOf, currency),
    staleTime: 60 * 1000, // 60s
  });
};

export const useAccountStatement = (accountId: string, fromDate: string, toDate: string) => {
  return useQuery({
    queryKey: ['account-statement', accountId, fromDate, toDate],
    queryFn: () => fetchAccountStatement(accountId, fromDate, toDate),
    staleTime: 30 * 1000, // 30s
  });
};

export const usePostJournalEntry = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: postJournalEntry,
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['trial-balance'] });
            queryClient.invalidateQueries({ queryKey: ['account-statement'] });
        },
    });
};

export const useChartOfAccounts = () => {
  return useQuery({
    queryKey: ['chart-of-accounts'],
    queryFn: fetchChartOfAccounts,
    staleTime: 300 * 1000, // 300s
  });
};
